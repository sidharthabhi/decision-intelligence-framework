import io
import os

# Must be set before the app (and its settings) is imported. Always overwrite
# DATABASE_URL: the suite drops every table, so it must never run against a
# database that happens to be exported in the shell.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/dif_test"
)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-for-hs256")

import openpyxl  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import Base, create_all_tables, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.utils import ratelimit  # noqa: E402

PASSWORD = "SecurePass123!"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(bind=engine)
    create_all_tables()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _clean_tables():
    ratelimit.reset_all()
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def signup(client, email="owner@example.com", name="Test Owner"):
    r = client.post("/api/v1/auth/signup", json={"full_name": name, "email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def owner(client):
    """Headers for a signed-up user with a petrol bunk business."""
    headers = signup(client)
    r = client.post(
        "/api/v1/business",
        json={"business_name": "Sunrise Petrol", "business_type": "petrol_bunk", "employee_count_estimate": "1-10"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return headers


def make_xlsx(sheets: dict) -> bytes:
    """{"Fuel Attendant": [ {col: val, ...}, ... ]} → .xlsx bytes."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet, rows in sheets.items():
        ws = wb.create_sheet(sheet)
        headers = list(rows[0].keys()) if rows else ["employee_id", "name"]
        ws.append(headers)
        for row in rows:
            ws.append([row.get(h) for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def attendant(emp_id="EMP001", name="Ravi", present=25, rating=4.5, fuel=0, safety=0, complaints=0):
    return {
        "employee_id": emp_id, "name": name, "role": "fuel_attendant",
        "days_present": present, "days_assigned": 26, "manager_rating": rating,
        "fuel_complaints": fuel, "safety_violations": safety, "customer_complaints": complaints,
    }


def upload(client, headers, rows, month, year=2026, overwrite=False, sheet="Fuel Attendant"):
    data = make_xlsx({sheet: rows})
    return client.post(
        "/api/v1/upload",
        data={"month": str(month), "year": str(year), "overwrite": str(overwrite).lower()},
        files={"file": ("perf.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
