"""Re-score every stored month with the current rules.

    python scripts/recalculate.py

Run it once after changing weights.py or the scoring code; otherwise months
that are already uploaded keep their old scores. Safe to run more than once.
Recorded decisions are not touched.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.database import SessionLocal  # noqa: E402
from app.models.business import Business  # noqa: E402
from app.models.employee import Employee  # noqa: E402
from app.models.performance import MonthlyPerformance  # noqa: E402
from app.services.excel import _analyse_month  # noqa: E402


def main() -> None:
    with SessionLocal() as db:
        rows = (
            db.query(MonthlyPerformance, Business.business_type)
            .join(Employee, Employee.id == MonthlyPerformance.employee_id)
            .join(Business, Business.id == Employee.business_id)
            .order_by(MonthlyPerformance.employee_id, MonthlyPerformance.month)
            .all()
        )
        changed = 0
        for perf, business_type in rows:       # oldest first: trends build on earlier months
            before = perf.overall_score
            _analyse_month(db, perf, business_type)
            changed += perf.overall_score != before
        db.commit()
    print(f"Recalculated {len(rows)} employee-months, {changed} scores changed.")


if __name__ == "__main__":
    main()
