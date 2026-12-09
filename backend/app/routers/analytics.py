from collections import Counter, defaultdict
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.business import Business
from app.models.decision import Decision
from app.models.employee import Employee
from app.models.performance import MonthlyPerformance
from app.models.suggestion import Suggestion
from app.routers.employees import _get_emp_or_404
from app.services.queries import latest_by_employee, month_label
from app.utils.dependencies import get_current_business

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])

SUGGESTIONS = ("Hike", "Retain", "Under Review")


def _active_employees(business: Business, db: Session) -> List[Employee]:
    return (
        db.query(Employee)
        .filter(Employee.business_id == business.id, Employee.status == "active")
        .order_by(Employee.employee_id)
        .all()
    )


def _team_trend(business: Business, db: Session, months: int = 12) -> List[Dict[str, Any]]:
    """Average score per month for active employees — the most recent N months."""
    rows = (
        db.query(
            MonthlyPerformance.month,
            func.avg(MonthlyPerformance.overall_score).label("avg_score"),
            func.count(MonthlyPerformance.id).label("n"),
        )
        .join(Employee)
        .filter(Employee.business_id == business.id, Employee.status == "active")
        .group_by(MonthlyPerformance.month)
        .order_by(MonthlyPerformance.month.desc())
        .limit(months)
        .all()
    )
    return [
        {
            "month":         month_label(m),
            "month_str":     m,
            "average_score": round(float(avg or 0), 2),
            "employees":     n,
        }
        for m, avg, n in reversed(rows)
    ]


def _decision_stats(business: Business, db: Session) -> Dict[str, Any]:
    rows = (
        db.query(Decision.system_suggestion, Decision.final_decision)
        .join(Employee)
        .filter(Employee.business_id == business.id)
        .all()
    )
    total = len(rows)
    compared = [r for r in rows if r.system_suggestion]
    overrides = sum(1 for r in compared if r.final_decision != r.system_suggestion)
    return {
        "total":         total,
        "overrides":     overrides,
        "agreements":    len(compared) - overrides,
        "override_rate": round(overrides / len(compared) * 100, 1) if compared else None,
    }


# ── dashboard ─────────────────────────────────────────────────────────────────

@router.get("/dashboard")
def dashboard_stats(
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    active = _active_employees(current_business, db)
    ids = [e.id for e in active]
    sugs = latest_by_employee(db, Suggestion, ids)
    perfs = latest_by_employee(db, MonthlyPerformance, ids)

    counts = Counter(s.suggestion for s in sugs.values())
    scores = [p.overall_score for p in perfs.values() if p.overall_score is not None]
    hike, retain = counts.get("Hike", 0), counts.get("Retain", 0)
    review = sum(counts.values()) - hike - retain

    return {
        "stats": {
            "total_employees":    len(active),
            "hike_count":         hike,
            "retain_count":       retain,
            "under_review_count": review,
            "team_average":       round(sum(scores) / len(scores), 1) if scores else 0.0,
        },
        "distribution": {"Hike": hike, "Retain": retain, "Under Review": review},
        "team_trend": _team_trend(current_business, db),
        "missing_banners": [
            {
                "employee_id":         e.employee_id,
                "name":                e.name,
                "consecutive_missing": e.consecutive_missing,
            }
            for e in active
            if (e.consecutive_missing or 0) >= 1
        ],
    }


# ── team analytics ────────────────────────────────────────────────────────────

@router.get("/team")
def team_analytics(
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    """Role-level breakdown, leaders, people needing attention, month-over-month
    change and how often owners override the system."""
    active = _active_employees(current_business, db)
    ids = [e.id for e in active]
    sugs = latest_by_employee(db, Suggestion, ids)
    perfs = latest_by_employee(db, MonthlyPerformance, ids)

    by_role: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"headcount": 0, "scores": [], **{s: 0 for s in SUGGESTIONS}}
    )
    trend_mix: Counter = Counter()
    people = []

    for e in active:
        p, s = perfs.get(e.id), sugs.get(e.id)
        r = by_role[e.role]
        r["headcount"] += 1
        if p and p.overall_score is not None:
            r["scores"].append(p.overall_score)
        if s:
            r[s.suggestion if s.suggestion in SUGGESTIONS else "Under Review"] += 1
            trend_mix[s.trend or "Insufficient Data"] += 1
        if p and p.overall_score is not None:
            people.append({
                "employee_id": e.employee_id,
                "name":        e.name,
                "role":        e.role,
                "score":       p.overall_score,
                "suggestion":  s.suggestion if s else None,
                "trend":       s.trend if s else None,
                "confidence":  s.confidence_score if s else None,
            })

    roles = [
        {
            "role":         role,
            "headcount":    d["headcount"],
            "avg_score":    round(sum(d["scores"]) / len(d["scores"]), 1) if d["scores"] else None,
            "hike":         d["Hike"],
            "retain":       d["Retain"],
            "under_review": d["Under Review"],
        }
        for role, d in sorted(by_role.items())
    ]

    ranked = sorted(people, key=lambda x: x["score"], reverse=True)
    needs_attention = sorted(
        (x for x in people if x["suggestion"] == "Under Review" or x["trend"] == "Declining"),
        key=lambda x: x["score"],
    )

    trend = _team_trend(current_business, db)
    mom = None
    if len(trend) >= 2:
        prev, last = trend[-2], trend[-1]
        mom = {
            "latest_month":  last["month"],
            "previous_month": prev["month"],
            "latest_avg":    last["average_score"],
            "previous_avg":  prev["average_score"],
            "change":        round(last["average_score"] - prev["average_score"], 2),
        }

    return {
        "roles":           roles,
        "top_performers":  ranked[:5],
        "needs_attention": needs_attention[:5],
        "trend_mix":       {k: trend_mix.get(k, 0) for k in ("Improving", "Stable", "Declining", "Insufficient Data")},
        "month_over_month": mom,
        "team_trend":      trend,
        "decisions":       _decision_stats(current_business, db),
    }


@router.get("/decisions")
def decision_log(
    limit: int = Query(50, ge=1, le=500),
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    """Business-wide decision log, newest first."""
    rows = (
        db.query(Decision, Employee)
        .join(Employee)
        .filter(Employee.business_id == current_business.id)
        .order_by(Decision.created_at.desc(), Decision.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "stats": _decision_stats(current_business, db),
        "items": [
            {
                "id":                d.id,
                "employee_id":       e.employee_id,
                "name":              e.name,
                "role":              e.role,
                "month":             d.month,
                "system_suggestion": d.system_suggestion,
                "final_decision":    d.final_decision,
                "reason":            d.reason,
                "is_override":       d.is_override,
                "created_at":        d.created_at,
            }
            for d, e in rows
        ],
    }


# ── per-employee history ─────────────────────────────────────────────────────

@router.get("/employee/{employee_id}/history")
def employee_history(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)

    perfs = (
        db.query(MonthlyPerformance)
        .filter(MonthlyPerformance.employee_id == emp.id)
        .order_by(MonthlyPerformance.month)
        .all()
    )
    sug_map = {
        s.month: s
        for s in db.query(Suggestion).filter(Suggestion.employee_id == emp.id).all()
    }

    history = []
    for p in perfs:
        sug = sug_map.get(p.month)
        history.append({
            "month":            p.month,
            "month_label":      month_label(p.month),
            "score":            p.overall_score,
            "role":             p.role,
            "suggestion":       sug.suggestion       if sug else None,
            "confidence":       sug.confidence_score if sug else None,
            "trend":            sug.trend            if sug else None,
            "metrics":          p.metrics,
            "metric_breakdown": p.metric_breakdown,
        })

    return {"employee_id": emp.employee_id, "name": emp.name, "role": emp.role, "history": history}


@router.get("/suggestions-summary")
def suggestions_summary(
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    """Latest suggestion for every active employee."""
    active = _active_employees(current_business, db)
    ids = [e.id for e in active]
    sugs = latest_by_employee(db, Suggestion, ids)
    perfs = latest_by_employee(db, MonthlyPerformance, ids)
    return [
        {
            "employee_id":   e.employee_id,
            "name":          e.name,
            "role":          e.role,
            "suggestion":    sugs[e.id].suggestion       if e.id in sugs else None,
            "confidence":    sugs[e.id].confidence_score if e.id in sugs else None,
            "trend":         sugs[e.id].trend            if e.id in sugs else None,
            "current_score": perfs[e.id].overall_score   if e.id in perfs else None,
        }
        for e in active
    ]
