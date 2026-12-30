"""Security rules: who can call what, limits, and hostile input."""
import io
import zipfile

import pytest
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.main import app
from app.utils.ratelimit import failed_login, login_limit, signup_limit
from tests.conftest import PASSWORD, attendant, make_xlsx, signup, upload

API = "/api/v1"
PUBLIC = {f"{API}/auth/signup", f"{API}/auth/login", f"{API}/auth/refresh"}


def _api_routes():
    """Every (method, path) the API serves, from its own schema."""
    return [
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items() if path.startswith(API)
        for method in methods
    ]


def _call(client, method, path, headers=None):
    return client.request(method, path.replace("{employee_id}", "EMP001").replace("{note_id}", "1"), headers=headers)


def _make_viewer():
    with engine.begin() as c:
        c.execute(text("UPDATE users SET role = 'viewer'"))


# ── access control ───────────────────────────────────────────────────────────

def test_every_route_needs_a_login(client):
    routes = [r for r in _api_routes() if r[1] not in PUBLIC]
    assert len(routes) > 20
    for method, path in routes:
        assert _call(client, method, path).status_code in (401, 403), (method, path)


def test_viewer_can_read_but_never_write(client, owner):
    upload(client, owner, [attendant()], month=1)
    _make_viewer()
    for method, path in _api_routes():
        if path in PUBLIC or path.endswith("/logout"):
            continue
        status = _call(client, method, path, owner).status_code
        if method == "GET":
            assert status != 403, path
        else:
            assert status == 403, (method, path)
    assert client.get(f"{API}/employees", headers=owner).json()[0]["employee_id"] == "EMP001"
    assert upload(client, owner, [attendant()], month=2).status_code == 403


def test_signup_cannot_choose_a_role(client):
    r = client.post(f"{API}/auth/signup", json={
        "full_name": "X", "email": "x@example.com", "password": PASSWORD, "role": "admin", "is_active": False,
    })
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["role"] == "owner" and "hashed_password" not in me


def test_other_business_cannot_be_reached(client, owner):
    upload(client, owner, [attendant()], month=1)
    note = client.post(f"{API}/employees/EMP001/notes", json={"note": "private"}, headers=owner).json()["id"]
    other = signup(client, email="other@example.com")
    client.post(f"{API}/business", json={"business_name": "O", "business_type": "petrol_bunk"}, headers=other)
    for method, path in _api_routes():
        if "{employee_id}" in path:
            r = client.request(method, path.replace("{employee_id}", "EMP001").replace("{note_id}", str(note)),
                               headers=other, json={"note": "x", "final_decision": "Hike", "name": "x"})
            assert r.status_code == 404, (method, path)


# ── sessions ─────────────────────────────────────────────────────────────────

def test_logout_ends_that_session_only(client):
    signup(client)
    login = {"email": "owner@example.com", "password": PASSWORD}
    a, b = (client.post(f"{API}/auth/login", json=login).json() for _ in range(2))
    ha, hb = ({"Authorization": f"Bearer {t['access_token']}"} for t in (a, b))
    renewed = client.post(f"{API}/auth/refresh", json={"refresh_token": a["refresh_token"]}).json()
    assert client.post(f"{API}/auth/logout", headers=ha).status_code == 200
    assert client.get(f"{API}/auth/me", headers=ha).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {renewed['access_token']}"}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": a["refresh_token"]}).status_code == 401
    assert client.get(f"{API}/auth/me", headers=hb).status_code == 200


# ── rate limits ──────────────────────────────────────────────────────────────

def test_password_guessing_is_blocked_per_ip(client):
    bad = {"email": "owner@example.com", "password": "Nope123!!"}
    codes = [client.post(f"{API}/auth/login", json=bad).status_code for _ in range(login_limit.limit + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {401}


def test_password_guessing_from_many_ips_is_blocked_per_account(client, monkeypatch):
    signup(client)
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "x-real-ip")
    for i in range(failed_login.limit):
        client.post(f"{API}/auth/login", json={"email": "owner@example.com", "password": "x"}, headers={"x-real-ip": f"10.0.0.{i}"})
    r = client.post(f"{API}/auth/login", json={"email": "OWNER@example.com", "password": "x"}, headers={"x-real-ip": "10.9.9.9"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_forged_forwarded_header_does_not_reset_the_limit(client):
    for i in range(signup_limit.limit + 1):
        r = client.post(f"{API}/auth/signup", headers={"X-Forwarded-For": f"1.2.3.{i}"},
                        json={"full_name": "X", "email": f"u{i}@example.com", "password": PASSWORD})
    assert r.status_code == 429


# ── headers + CORS ───────────────────────────────────────────────────────────

def test_security_headers_also_on_errors(client, owner, monkeypatch):
    monkeypatch.setattr("app.routers.analytics._active_employees", lambda *a: 1 / 0)
    crash = client.get(f"{API}/analytics/team", headers={**owner, "Origin": settings.cors_origins[0]})
    assert crash.status_code == 500 and crash.json() == {"detail": "Internal server error"}
    assert crash.headers["access-control-allow-origin"] == settings.cors_origins[0]
    for r in (crash, client.get(f"{API}/auth/me")):
        assert r.headers["cache-control"] == "no-store"
        assert "default-src 'none'" in r.headers["content-security-policy"]
        assert r.headers["x-frame-options"] == "DENY"


def test_unknown_origin_gets_no_cors_access(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_validation_error_does_not_echo_the_password(client):
    r = client.post(f"{API}/auth/signup", json={"full_name": "X", "email": "x@example.com", "password": "hunter2"})
    assert r.status_code == 422 and "hunter2" not in r.text


# ── hostile input ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("body", [
    {"employee_id": "E" * 51, "name": "x", "role": "cashier"},
    {"employee_id": "E1", "name": "x" * 201, "role": "cashier"},
    {"employee_id": "E1", "name": "a\x00b", "role": "cashier"},
    {"employee_id": "E1", "name": "   ", "role": "cashier"},
])
def test_bad_text_is_rejected_not_a_crash(client, owner, body):
    assert client.post(f"{API}/employees", json=body, headers=owner).status_code == 422


def test_null_byte_in_url_is_rejected(client, owner):
    assert client.get(f"{API}/employees/a%00b", headers=owner).status_code == 400
    assert client.get(f"{API}/employees?search=a%00b", headers=owner).status_code == 400


def test_oversized_body_is_refused_before_login_check(client):
    big = b"x" * ((settings.MAX_UPLOAD_MB + 2) * 1024 * 1024)
    r = client.post(f"{API}/upload", data={"month": "1", "year": "2026"}, files={"file": ("a.xlsx", big)})
    assert r.status_code == 413


@pytest.mark.parametrize("change", [
    {"fuel_complaints": -10}, {"safety_violations": "one"}, {"customer_complaints": "inf"},
    {"days_present": "abc"}, {"days_present": None}, {"manager_rating": "nan"},
    {"name": "x" * 201}, {"employee_id": "E" * 51},
])
def test_bad_cells_are_reported(client, owner, change):
    r = upload(client, owner, [{**attendant(), **change}], month=1)
    assert r.status_code == 422 and "Row 2" in str(r.json()["detail"])


def test_misspelt_header_cannot_hide_violations(client, owner):
    row = attendant()
    del row["safety_violations"]
    r = upload(client, owner, [{**row, "safety_violation": 3}], month=1)
    assert r.status_code == 422 and "missing columns: safety_violations" in str(r.json()["detail"])


def test_blank_metric_is_still_allowed(client, owner):
    assert upload(client, owner, [{**attendant(), "fuel_complaints": None}], month=1).status_code == 200


def _send(client, owner, data):
    return client.post(f"{API}/upload", data={"month": "1", "year": "2026"},
                       files={"file": ("a.xlsx", data)}, headers=owner)


def test_zip_bomb_and_fake_xlsx_are_rejected(client, owner):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", b"0" * (60 * 1024 * 1024))
    assert "too much data" in _send(client, owner, buf.getvalue()).text
    assert "not a valid Excel" in _send(client, owner, b"hello").text


def test_too_many_rows_rejected(client, owner):
    rows = [attendant(f"E{i}") for i in range(5001)]
    assert "more than 5000 rows" in _send(client, owner, make_xlsx({"Fuel Attendant": rows})).text


def test_openpyxl_uses_the_safe_xml_parser():
    import openpyxl
    assert openpyxl.DEFUSEDXML


def test_changing_business_type_deletes_upload_history(client, owner):
    upload(client, owner, [attendant()], month=1)
    client.post(f"{API}/business/change-type", json={"new_type": "warehouse", "confirmation": "DELETE"}, headers=owner)
    assert client.get(f"{API}/upload/history", headers=owner).json() == []
