"""Batched lookups shared by routers.

The original code ran 2–3 queries per employee to find their latest score
and suggestion (an N+1 pattern). These helpers fetch the same data for a
whole list of employees in a single query each.
"""
from typing import Dict, Iterable, Type, TypeVar

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.performance import MonthlyPerformance

T = TypeVar("T")

MONTH_SHORT = {
    "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
    "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
    "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
}


def month_label(month_str: str) -> str:
    """'2025-03' → 'Mar 2025'."""
    parts = (month_str or "").split("-")
    if len(parts) != 2:
        return month_str
    return f"{MONTH_SHORT.get(parts[1], parts[1])} {parts[0]}"


def latest_by_employee[T](db: Session, model: Type[T], employee_ids: Iterable[int]) -> Dict[int, T]:
    """Latest row (by 'YYYY-MM' month) of `model` for each employee id."""
    ids = list(employee_ids)
    if not ids:
        return {}
    latest = (
        select(model.employee_id, func.max(model.month).label("max_month"))  # type: ignore[attr-defined]
        .where(model.employee_id.in_(ids))  # type: ignore[attr-defined]
        .group_by(model.employee_id)  # type: ignore[attr-defined]
        .subquery()
    )
    rows = db.scalars(
        select(model).join(
            latest,
            and_(
                model.employee_id == latest.c.employee_id,  # type: ignore[attr-defined]
                model.month == latest.c.max_month,  # type: ignore[attr-defined]
            ),
        )
    ).all()
    return {r.employee_id: r for r in rows}  # type: ignore[attr-defined]


def months_tracked_by_employee(db: Session, employee_ids: Iterable[int]) -> Dict[int, int]:
    ids = list(employee_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(MonthlyPerformance.employee_id, func.count(MonthlyPerformance.id))
        .where(MonthlyPerformance.employee_id.in_(ids))
        .group_by(MonthlyPerformance.employee_id)
    ).all()
    return {emp_id: count for emp_id, count in rows}
