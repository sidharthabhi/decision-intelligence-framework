"""
Seed script — creates a demo login and business, and (optionally) six months
of sample performance data so the dashboard has something to show.

    cd backend
    python scripts/migrate.py        # create / upgrade tables first
    python seed.py                   # demo user (read-only) + business
    python seed.py --with-data       # ...plus 6 months of sample uploads

Safe to run more than once.
"""
import io
import os
import random
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))

import openpyxl  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models.business import Business  # noqa: E402
from app.models.employee import Employee  # noqa: E402
from app.models.performance import UploadHistory  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.excel import process_upload  # noqa: E402
from app.utils.security import get_password_hash  # noqa: E402

DEMO_EMAIL    = "raj@example.com"
DEMO_PASSWORD = "SecurePass123!"
DEMO_NAME     = "Rajesh Kumar"

# (employee_id, name, sheet, profile) — profile shapes their 6-month story
STAFF = [
    ("EMP001", "Ravi Teja",      "Fuel Attendant",  "rising"),
    ("EMP002", "Sravani Reddy",  "Fuel Attendant",  "steady_high"),
    ("EMP003", "Kiran Kumar",    "Fuel Attendant",  "falling"),
    ("EMP004", "Mahesh Babu",    "Fuel Attendant",  "safety_incident"),
    ("EMP005", "Lakshmi Devi",   "Cashier",         "steady_high"),
    ("EMP006", "Arjun Rao",      "Cashier",         "average"),
    ("EMP007", "Priya Sharma",   "Service Manager", "rising"),
    ("EMP008", "Suresh Goud",    "Cleaner",         "low_attendance"),
]


def _row(sheet: str, emp_id: str, name: str, profile: str, m: int, rng: random.Random) -> dict:
    """One month of metrics; m = 0..5 (oldest → newest)."""
    present, rating, issues = 24, 4.0, 0
    if profile == "rising":
        present, rating, issues = 21 + m, round(3.2 + m * 0.35, 1), max(0, 2 - m)
    elif profile == "steady_high":
        present, rating = 25 + rng.choice([0, 1]), 4.6
    elif profile == "falling":
        present, rating, issues = 26 - m, round(4.6 - m * 0.3, 1), m // 2
    elif profile == "average":
        present, rating, issues = 23, 3.8, rng.choice([0, 1])
    elif profile == "low_attendance":
        present, rating = 17 + rng.choice([0, 1]), 3.5
    rating = min(5.0, max(1.0, rating))
    base = {"employee_id": emp_id, "name": name, "days_present": min(present, 26),
            "days_assigned": 26, "manager_rating": rating}

    if sheet == "Fuel Attendant":
        safety = 1 if (profile == "safety_incident" and m == 5) else 0
        return {**base, "fuel_complaints": issues, "safety_violations": safety, "customer_complaints": issues}
    if sheet == "Cashier":
        return {**base, "cash_mismatch_incidents": issues, "billing_errors": issues, "customer_complaints": 0}
    if sheet == "Service Manager":
        return {**base, "escalated_issues": issues, "major_safety_violations": 0,
                "team_performance_score": 70 + m * 4}
    return {**base, "cleanliness_score": 82, "task_completion_pct": 85, "cleanliness_failures": 1}  # Cleaner


def _workbook(m: int, rng: random.Random) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    sheets: dict = {}
    for emp_id, name, sheet, profile in STAFF:
        sheets.setdefault(sheet, []).append(_row(sheet, emp_id, name, profile, m, rng))
    for sheet, rows in sheets.items():
        ws = wb.create_sheet(sheet)
        headers = list(rows[0].keys())
        ws.append(headers)
        for r in rows:
            ws.append([r[h] for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _last_six_months() -> list:
    today = date.today().replace(day=1)
    out = []
    y, mo = today.year, today.month
    for _ in range(6):
        mo -= 1
        if mo == 0:
            y, mo = y - 1, 12
        out.append((y, mo))
    return list(reversed(out))


def main(with_data: bool) -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == DEMO_EMAIL).first()
        if user:
            print(f"✓ Demo user already exists  →  {DEMO_EMAIL}")
        else:
            user = User(full_name=DEMO_NAME, email=DEMO_EMAIL, hashed_password=get_password_hash(DEMO_PASSWORD))
            db.add(user)
            db.commit()
            db.refresh(user)
            print(f"✓ Created demo user  →  {DEMO_EMAIL}")

        # its password is public, so visitors must not be able to change anything
        user.role = "viewer"
        db.commit()

        biz = db.query(Business).filter(Business.user_id == user.id).first()
        if biz:
            print(f"✓ Demo business already exists  →  {biz.business_name} ({biz.business_type})")
        else:
            biz = Business(user_id=user.id, business_name="Sunrise Petrol Bunk",
                           business_type="petrol_bunk", employee_count_estimate="1-10")
            db.add(biz)
            db.commit()
            db.refresh(biz)
            print(f"✓ Created demo business  →  {biz.business_name}")

        if with_data:
            if db.query(Employee).filter(Employee.business_id == biz.id).count():
                print("✓ Sample performance data already loaded")
            else:
                # also repairs a demo that was emptied before it became read-only
                db.query(UploadHistory).filter(UploadHistory.business_id == biz.id).delete()
                biz.business_type = "petrol_bunk"
                rng = random.Random(42)
                for m, (year, month) in enumerate(_last_six_months()):
                    ok, summary, errors = process_upload(
                        file_bytes=_workbook(m, rng), filename=f"sample_{year}_{month:02d}.xlsx",
                        business_id=biz.id, business_type=biz.business_type,
                        month=month, year=year, overwrite=False, db=db,
                    )
                    if not ok:
                        raise SystemExit(f"Sample upload failed for {year}-{month:02d}: {errors}")
                print(f"✓ Loaded 6 months of sample data for {len(STAFF)} employees")
    finally:
        db.close()

    print()
    print("─" * 45)
    print("  Seed complete!")
    print(f"  Email:    {DEMO_EMAIL}")
    print(f"  Password: {DEMO_PASSWORD}")
    print("─" * 45)


if __name__ == "__main__":
    main(with_data="--with-data" in sys.argv)
