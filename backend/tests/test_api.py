"""End-to-end API tests against a real PostgreSQL database."""
import io

import openpyxl

from tests.conftest import PASSWORD, attendant, signup, upload

API = "/api/v1"


# ── health + auth ────────────────────────────────────────────────────────────

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"


def test_signup_login_me(client):
    signup(client, email="Mixed.Case@Example.com")
    r = client.post(f"{API}/auth/login", json={"email": "mixed.case@example.com", "password": PASSWORD})
    assert r.status_code == 200
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "mixed.case@example.com"


def test_duplicate_email_rejected_case_insensitively(client):
    signup(client, email="a@example.com")
    r = client.post(f"{API}/auth/signup", json={"full_name": "X", "email": "A@example.com", "password": PASSWORD})
    assert r.status_code == 400


def test_weak_password_rejected(client):
    r = client.post(f"{API}/auth/signup", json={"full_name": "X", "email": "x@example.com", "password": "weak"})
    assert r.status_code == 422


def test_wrong_password(client):
    signup(client)
    r = client.post(f"{API}/auth/login", json={"email": "owner@example.com", "password": "Nope123!!"})
    assert r.status_code == 401


def test_refresh_flow(client):
    r = client.post(f"{API}/auth/signup", json={"full_name": "X", "email": "r@example.com", "password": PASSWORD})
    refresh = r.json()["refresh_token"]
    r2 = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh})
    assert r2.status_code == 200 and r2.json()["access_token"]
    # an access token is not accepted as a refresh token
    bad = client.post(f"{API}/auth/refresh", json={"refresh_token": r.json()["access_token"]})
    assert bad.status_code == 401


def test_protected_routes_require_token(client):
    assert client.get(f"{API}/employees").status_code in (401, 403)
    bad = client.get(f"{API}/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401


# ── template + upload pipeline ───────────────────────────────────────────────

def test_template_has_a_sheet_per_role_with_unique_sample_ids(client, owner):
    r = client.get(f"{API}/upload/template", params={"month": 3, "year": 2026}, headers=owner)
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert "Instructions" in wb.sheetnames
    role_sheets = [s for s in wb.sheetnames if s != "Instructions"]
    assert len(role_sheets) == 4
    sample_ids = [wb[s]["A2"].value for s in role_sheets]
    assert len(set(sample_ids)) == len(sample_ids)


def test_filled_template_uploads(client, owner):
    """The generated template, unchanged, must be accepted by the uploader."""
    t = client.get(f"{API}/upload/template", params={"month": 1, "year": 2026}, headers=owner)
    r = client.post(
        f"{API}/upload",
        data={"month": "1", "year": "2026"},
        files={"file": ("t.xlsx", t.content, "application/octet-stream")},
        headers=owner,
    )
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["total_processed"] == 4


def test_upload_creates_employees_and_suggestions(client, owner):
    r = upload(client, owner, [attendant("EMP001", "Ravi"), attendant("EMP002", "Sita", safety=1)], month=1)
    assert r.status_code == 200, r.text
    assert sorted(r.json()["summary"]["new_employees"]) == ["EMP001", "EMP002"]

    emps = {e["employee_id"]: e for e in client.get(f"{API}/employees", headers=owner).json()}
    assert emps["EMP001"]["current_score"] > 90
    assert emps["EMP002"]["current_suggestion"] == "Under Review"   # zero tolerance


def test_upload_validation_errors(client, owner):
    bad = attendant("EMP001", present=30)   # present > assigned
    r = upload(client, owner, [bad], month=1)
    assert r.status_code == 422
    assert "cannot exceed" in str(r.json()["detail"])


def test_duplicate_ids_across_sheets_rejected(client, owner):
    from tests.conftest import make_xlsx
    data = make_xlsx({"Fuel Attendant": [attendant("EMP001")], "Cashier": [{
        "employee_id": "EMP001", "name": "Dup", "days_present": 20, "days_assigned": 26, "manager_rating": 4,
    }]})
    r = client.post(f"{API}/upload", data={"month": "1", "year": "2026"},
                    files={"file": ("x.xlsx", data, "application/octet-stream")}, headers=owner)
    assert r.status_code == 422 and "Duplicate" in str(r.json()["detail"])


def test_non_xlsx_rejected(client, owner):
    r = client.post(f"{API}/upload", data={"month": "1", "year": "2026"},
                    files={"file": ("x.csv", b"a,b", "text/csv")}, headers=owner)
    assert r.status_code == 400


def test_overwrite_needs_confirmation(client, owner):
    upload(client, owner, [attendant()], month=1)
    r = upload(client, owner, [attendant(rating=2)], month=1)
    assert r.json()["needs_overwrite_confirmation"] is True
    r2 = upload(client, owner, [attendant(rating=2)], month=1, overwrite=True)
    assert r2.status_code == 200


def test_missing_counter_not_double_counted_on_reupload(client, owner):
    upload(client, owner, [attendant("EMP001"), attendant("EMP002")], month=1)
    upload(client, owner, [attendant("EMP001")], month=2)
    upload(client, owner, [attendant("EMP001")], month=2, overwrite=True)
    banners = client.get(f"{API}/analytics/dashboard", headers=owner).json()["missing_banners"]
    assert banners == [{"employee_id": "EMP002", "name": "Ravi", "consecutive_missing": 1}]


def test_backfilled_month_does_not_see_future(client, owner):
    for month, rating in ((3, 4.0), (4, 4.5), (5, 5.0)):
        upload(client, owner, [attendant(rating=rating)], month=month)
    # back-fill January — its suggestion must be based on January only
    upload(client, owner, [attendant(rating=3.0)], month=1)
    hist = client.get(f"{API}/analytics/employee/EMP001/history", headers=owner).json()["history"]
    jan = next(h for h in hist if h["month"] == "2026-01")
    assert jan["trend"] == "Insufficient Data"


def test_four_months_of_improvement_reaches_hike(client, owner):
    for month, rating in ((1, 3.0), (2, 4.0), (3, 4.5), (4, 5.0)):
        upload(client, owner, [attendant(present=24 + month // 2, rating=rating)], month=month)
    emp = client.get(f"{API}/employees/EMP001", headers=owner).json()
    assert emp["current_trend"] == "Improving"
    assert emp["current_suggestion"] == "Hike"


# ── employees ────────────────────────────────────────────────────────────────

def test_search_escapes_wildcards(client, owner):
    upload(client, owner, [attendant("EMP001", "Ravi"), attendant("EMP002", "Sita")], month=1)
    assert len(client.get(f"{API}/employees", params={"search": "%"}, headers=owner).json()) == 0
    assert len(client.get(f"{API}/employees", params={"search": "sit"}, headers=owner).json()) == 1


def test_inactive_and_reactivate(client, owner):
    upload(client, owner, [attendant()], month=1)
    client.post(f"{API}/employees/EMP001/inactive", headers=owner)
    assert client.get(f"{API}/employees", headers=owner).json() == []
    inactive = client.get(f"{API}/employees", params={"status": "inactive"}, headers=owner).json()
    assert [e["employee_id"] for e in inactive] == ["EMP001"]
    client.post(f"{API}/employees/EMP001/reactivate", headers=owner)
    assert len(client.get(f"{API}/employees", headers=owner).json()) == 1


def test_businesses_are_isolated(client, owner):
    upload(client, owner, [attendant()], month=1)
    other = signup(client, email="other@example.com")
    client.post(f"{API}/business", json={"business_name": "B", "business_type": "petrol_bunk"}, headers=other)
    assert client.get(f"{API}/employees/EMP001", headers=other).status_code == 404
    assert client.get(f"{API}/employees/EMP001/report.pdf", headers=other).status_code == 404


# ── decision log ─────────────────────────────────────────────────────────────

def test_decision_matching_suggestion_needs_no_reason(client, owner):
    upload(client, owner, [attendant()], month=1)
    sug = client.get(f"{API}/employees/EMP001", headers=owner).json()["current_suggestion"]
    r = client.post(f"{API}/employees/EMP001/decisions", json={"final_decision": sug}, headers=owner)
    assert r.status_code == 201
    assert r.json()["is_override"] is False and r.json()["system_suggestion"] == sug


def test_override_requires_reason(client, owner):
    upload(client, owner, [attendant(safety=1)], month=1)     # system says Under Review
    r = client.post(f"{API}/employees/EMP001/decisions", json={"final_decision": "Hike"}, headers=owner)
    assert r.status_code == 422
    r = client.post(f"{API}/employees/EMP001/decisions",
                    json={"final_decision": "Hike", "reason": "Violation was a reporting error"}, headers=owner)
    assert r.status_code == 201 and r.json()["is_override"] is True

    detail = client.get(f"{API}/employees/EMP001", headers=owner).json()
    assert detail["decisions"][0]["final_decision"] == "Hike"

    log = client.get(f"{API}/analytics/decisions", headers=owner).json()
    assert log["stats"] == {"total": 1, "overrides": 1, "agreements": 0, "override_rate": 100.0}
    assert log["items"][0]["name"] == "Ravi"


def test_invalid_decision_rejected(client, owner):
    upload(client, owner, [attendant()], month=1)
    r = client.post(f"{API}/employees/EMP001/decisions", json={"final_decision": "Fire them"}, headers=owner)
    assert r.status_code == 422


# ── PDF + analytics ──────────────────────────────────────────────────────────

def test_pdf_report(client, owner):
    for m in (1, 2, 3):
        upload(client, owner, [attendant(rating=4 + m * 0.3)], month=m)
    client.post(f"{API}/employees/EMP001/notes", json={"note": "Great with customers — “always polite”"}, headers=owner)
    r = client.get(f"{API}/employees/emp001/report.pdf", headers=owner)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 1500


def test_team_analytics(client, owner):
    upload(client, owner, [attendant("EMP001", "Ravi"), attendant("EMP002", "Sita", present=15)], month=1)
    upload(client, owner, [attendant("EMP001", "Ravi"), attendant("EMP002", "Sita", present=14)], month=2)
    t = client.get(f"{API}/analytics/team", headers=owner).json()
    assert t["roles"][0]["role"] == "fuel_attendant" and t["roles"][0]["headcount"] == 2
    assert t["top_performers"][0]["employee_id"] == "EMP001"
    assert [p["employee_id"] for p in t["needs_attention"]] == ["EMP002"]
    assert t["month_over_month"]["latest_month"] == "Feb 2026"
    assert t["decisions"]["override_rate"] is None


def test_team_trend_keeps_most_recent_twelve_months(client, owner):
    for year, month in [(2025, m) for m in range(1, 13)] + [(2026, 1), (2026, 2)]:
        upload(client, owner, [attendant()], month=month, year=year)
    trend = client.get(f"{API}/analytics/dashboard", headers=owner).json()["team_trend"]
    assert len(trend) == 12
    assert trend[0]["month_str"] == "2025-03" and trend[-1]["month_str"] == "2026-02"


# ── regressions from the v2.1 review ─────────────────────────────────────────

def _with_bad_dimension(xlsx: bytes, ref: str = "A1") -> bytes:
    """Rewrite every sheet's <dimension ref=...> the way buggy exporters do."""
    import re
    import zipfile
    src, out = zipfile.ZipFile(io.BytesIO(xlsx)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet"):
                data = re.sub(rb'<dimension ref="[^"]*"', f'<dimension ref="{ref}"'.encode(), data)
            dst.writestr(item, data)
    return out.getvalue()


def test_wrong_dimension_tag_does_not_drop_rows(client, owner):
    from tests.conftest import make_xlsx
    data = _with_bad_dimension(make_xlsx({"Fuel Attendant": [attendant("EMP001"), attendant("EMP002", "Sita")]}))
    r = client.post(f"{API}/upload", data={"month": "1", "year": "2026"},
                    files={"file": ("x.xlsx", data, "application/octet-stream")}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["total_processed"] == 2
    emp = client.get(f"{API}/employees/EMP001", headers=owner).json()
    assert emp["current_score"] > 90   # metric columns were read, not defaulted


def test_corrected_reupload_fixes_missing_counters(client, owner):
    upload(client, owner, [attendant("EMP001"), attendant("EMP002", "Sita")], month=1)
    upload(client, owner, [attendant("EMP001")], month=2)                       # EMP002 missing
    upload(client, owner, [attendant("EMP001"), attendant("EMP002", "Sita")], month=2, overwrite=True)
    assert client.get(f"{API}/analytics/dashboard", headers=owner).json()["missing_banners"] == []
    # corrected again, now without EMP001: their Feb row is replaced and they count as missing
    r = upload(client, owner, [attendant("EMP002", "Sita")], month=2, overwrite=True)
    assert r.json()["summary"]["absent_employees"] == ["EMP001"]
    banners = client.get(f"{API}/analytics/dashboard", headers=owner).json()["missing_banners"]
    assert [b["employee_id"] for b in banners] == ["EMP001"]


def test_backfill_does_not_reactivate_leavers(client, owner):
    upload(client, owner, [attendant("EMP001"), attendant("EMP002", "Sita")], month=3)
    client.post(f"{API}/employees/EMP002/inactive", headers=owner)
    r = upload(client, owner, [attendant("EMP001"), attendant("EMP002", "Sita")], month=1)
    assert r.json()["summary"]["reactivations"] == []
    inactive = client.get(f"{API}/employees", params={"status": "inactive"}, headers=owner).json()
    assert [e["employee_id"] for e in inactive] == ["EMP002"]


def test_current_month_upload_reactivates(client, owner):
    upload(client, owner, [attendant("EMP001")], month=1)
    client.post(f"{API}/employees/EMP001/inactive", headers=owner)
    r = upload(client, owner, [attendant("EMP001")], month=2)
    assert r.json()["summary"]["reactivations"] == ["EMP001"]


def test_backfill_reanalyses_later_months(client, owner):
    upload(client, owner, [attendant(present=23)], month=2)
    upload(client, owner, [attendant(present=26)], month=3)
    before = client.get(f"{API}/employees/EMP001", headers=owner).json()
    assert before["current_trend"] == "Insufficient Data"
    upload(client, owner, [attendant(present=20)], month=1)      # back-fill January
    after = client.get(f"{API}/employees/EMP001", headers=owner).json()
    assert after["current_trend"] == "Improving"
    assert after["suggestion_detail"]["explanation"]["months_tracked"] == 3
    assert after["suggestion_detail"]["month"] == "2026-03"


def test_counters_work_after_business_type_change(client, owner):
    upload(client, owner, [attendant("EMP001")], month=5)
    client.post(f"{API}/business/change-type", json={"new_type": "petrol_bunk", "confirmation": "DELETE"}, headers=owner)
    upload(client, owner, [attendant("EMP010"), attendant("EMP011", "Sita")], month=2)
    r = upload(client, owner, [attendant("EMP010")], month=3)
    assert r.json()["summary"]["absent_employees"] == ["EMP011"]


def test_recalculate_applies_current_rules_to_stored_months(client, owner):
    from sqlalchemy import text

    from app.database import engine
    from scripts.recalculate import main
    upload(client, owner, [attendant("EMP001")], month=1)
    before = client.get(f"{API}/employees/EMP001", headers=owner).json()
    with engine.begin() as c:
        c.execute(text("UPDATE monthly_performance SET overall_score = 1"))
        c.execute(text("UPDATE suggestions SET suggestion = 'Under Review'"))
    main()
    assert client.get(f"{API}/employees/EMP001", headers=owner).json() == before


def test_pdf_handles_long_reasons_and_odd_ids(client, owner):
    upload(client, owner, [attendant('EMP"9', "Ravi ₹ Teja")], month=1)
    client.post(f"{API}/employees/EMP%229/decisions",
                json={"final_decision": "Hike", "reason": "Long reason " * 60}, headers=owner)
    r = client.get(f"{API}/employees/EMP%229/report.pdf", headers=owner)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    cd = r.headers["content-disposition"]
    assert 'filename="EMP_9_performance_report.pdf"' in cd
    assert "filename*=UTF-8''EMP%229_performance_report.pdf" in cd
