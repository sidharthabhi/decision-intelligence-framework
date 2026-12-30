import re
from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.business import Business
from app.models.decision import DECISION_OPTIONS, Decision
from app.models.employee import Employee
from app.models.performance import MonthlyPerformance
from app.models.suggestion import OwnerNote, Suggestion
from app.models.user import User
from app.schemas.employee import DecisionCreate, EmployeeCreate, EmployeeUpdate, NoteCreate
from app.services.queries import latest_by_employee, month_label, months_tracked_by_employee
from app.services.report import build_employee_report
from app.services.suggestion import get_auto_note
from app.services.weights import get_roles
from app.utils.dependencies import get_current_business, get_current_user
from app.utils.http import attachment
from app.utils.ratelimit import report_limit

router = APIRouter(prefix="/api/v1/employees", tags=["Employees"])


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_emp_or_404(employee_id: str, business: Business, db: Session) -> Employee:
    emp = db.query(Employee).filter(
        Employee.business_id == business.id,
        Employee.employee_id == employee_id.upper(),
    ).first()
    if not emp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee '{employee_id}' not found",
        )
    return emp


def _enrich_many(employees: List[Employee], db: Session) -> List[Dict[str, Any]]:
    """Current score / suggestion / confidence / trend for a list of employees,
    in three queries total instead of three per employee."""
    ids = [e.id for e in employees]
    perfs = latest_by_employee(db, MonthlyPerformance, ids)
    sugs = latest_by_employee(db, Suggestion, ids)
    tracked = months_tracked_by_employee(db, ids)

    out = []
    for emp in employees:
        p, s = perfs.get(emp.id), sugs.get(emp.id)
        out.append({
            "id":                 emp.id,
            "employee_id":        emp.employee_id,
            "name":               emp.name,
            "role":               emp.role,
            "status":             emp.status,
            "date_joined":        emp.date_joined,
            "date_left":          emp.date_left,
            "months_tracked":     tracked.get(emp.id, 0),
            "current_score":      p.overall_score    if p else None,
            "current_suggestion": s.suggestion       if s else None,
            "current_confidence": s.confidence_score if s else None,
            "current_trend":      s.trend            if s else None,
        })
    return out


def _decision_out(d: Decision) -> Dict[str, Any]:
    return {
        "id":                d.id,
        "month":             d.month,
        "system_suggestion": d.system_suggestion,
        "system_confidence": d.system_confidence,
        "final_decision":    d.final_decision,
        "reason":            d.reason,
        "is_override":       d.is_override,
        "created_at":        d.created_at,
    }


def _build_detail(emp: Employee, db: Session) -> dict:
    """Full employee detail — history, suggestion breakdown, notes, decisions."""
    perfs = (
        db.query(MonthlyPerformance)
        .filter(MonthlyPerformance.employee_id == emp.id)
        .order_by(MonthlyPerformance.month)
        .all()
    )
    latest_sug = (
        db.query(Suggestion)
        .filter(Suggestion.employee_id == emp.id)
        .order_by(Suggestion.month.desc())
        .first()
    )
    notes = (
        db.query(OwnerNote)
        .filter(OwnerNote.employee_id == emp.id)
        .order_by(OwnerNote.created_at.desc())
        .all()
    )
    decisions = (
        db.query(Decision)
        .filter(Decision.employee_id == emp.id)
        .order_by(Decision.created_at.desc(), Decision.id.desc())
        .all()
    )

    scores = [p.overall_score or 0 for p in perfs]
    perf_history = []
    for i, p in enumerate(perfs):
        prev  = scores[i - 1] if i > 0 else scores[i]
        curr  = scores[i]
        arrow = "↗" if curr > prev else ("↘" if curr < prev else "→")
        dp    = float((p.metrics or {}).get("days_present", 0) or 0)
        da    = float((p.metrics or {}).get("days_assigned", 1) or 1)
        perf_history.append({
            "month":       month_label(p.month),
            "month_str":   p.month,
            "score":       curr,
            "attendance":  round(dp / da * 100, 1) if da else 0,
            "trend_arrow": arrow,
            "role":        p.role,
        })

    sug_detail = None
    if latest_sug:
        sug_detail = {
            "suggestion":       latest_sug.suggestion,
            "confidence_score": latest_sug.confidence_score,
            "trend":            latest_sug.trend,
            "auto_triggered":   latest_sug.auto_triggered,
            "explanation":      latest_sug.explanation or {},
            "red_flags":        latest_sug.red_flags or [],
            "month":            latest_sug.month,
        }

    latest_score = scores[-1] if scores else None

    return {
        "id":                  emp.id,
        "employee_id":         emp.employee_id,
        "name":                emp.name,
        "role":                emp.role,
        "status":              emp.status,
        "date_joined":         emp.date_joined,
        "date_left":           emp.date_left,
        "months_tracked":      len(perfs),
        "current_score":       latest_score,
        "current_suggestion":  latest_sug.suggestion       if latest_sug else None,
        "current_confidence":  latest_sug.confidence_score if latest_sug else None,
        "current_trend":       latest_sug.trend            if latest_sug else None,
        "performance_history": perf_history,
        "suggestion_detail":   sug_detail,
        "owner_notes": [
            {"id": n.id, "note": n.note, "month": n.month, "year": n.year, "created_at": n.created_at}
            for n in notes
        ],
        "decisions":           [_decision_out(d) for d in decisions],
        "decision_options":    DECISION_OPTIONS,
        "auto_note":           get_auto_note(latest_score) if latest_score else None,
    }


# ── LIST ──────────────────────────────────────────────────────────────────────

@router.get("")
def list_employees(
    emp_status: Optional[str] = Query(None, alias="status"),
    suggestion: Optional[str] = Query(None),
    search:     Optional[str] = Query(None, max_length=100),
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    q = db.query(Employee).filter(Employee.business_id == current_business.id)

    # default to active only unless explicitly requested
    q = q.filter(Employee.status == (emp_status or "active"))

    if search:
        # escape LIKE wildcards so "%" or "_" in a search are literal
        pattern = "%" + re.sub(r"([\\%_])", r"\\\1", search) + "%"
        q = q.filter(
            Employee.name.ilike(pattern, escape="\\")
            | Employee.employee_id.ilike(pattern, escape="\\")
        )

    enriched = _enrich_many(q.order_by(Employee.employee_id).all(), db)

    if suggestion and suggestion.lower() != "all":
        enriched = [e for e in enriched if e.get("current_suggestion") == suggestion]

    return enriched


# ── CREATE ────────────────────────────────────────────────────────────────────

@router.post("", status_code=status.HTTP_201_CREATED)
def create_employee(
    data: EmployeeCreate,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    valid_roles = get_roles(current_business.business_type)
    if data.role not in valid_roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{data.role}'. Valid roles for {current_business.business_type}: {', '.join(valid_roles)}",
        )

    existing = db.query(Employee).filter(
        Employee.business_id == current_business.id,
        Employee.employee_id == data.employee_id,
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Employee ID '{data.employee_id}' already exists in this business",
        )

    emp = Employee(
        business_id=current_business.id,
        employee_id=data.employee_id,
        name=data.name,
        role=data.role,
        status="active",
        consecutive_missing=0,
        date_joined=date.today(),
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)

    return {
        "message":     f"Employee {data.employee_id} added successfully",
        "id":          emp.id,
        "employee_id": emp.employee_id,
    }


# ── DETAIL ────────────────────────────────────────────────────────────────────

@router.get("/{employee_id}")
def get_employee(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    return _build_detail(_get_emp_or_404(employee_id, current_business, db), db)


@router.get(
    "/{employee_id}/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
    dependencies=[Depends(report_limit.by_ip)],
)
def employee_report(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    """Download a one-page PDF performance report for this employee."""
    emp = _get_emp_or_404(employee_id, current_business, db)
    pdf = build_employee_report(_build_detail(emp, db), current_business.business_name)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers=attachment(f"{emp.employee_id}_performance_report.pdf"),
    )


# ── UPDATE ────────────────────────────────────────────────────────────────────

@router.put("/{employee_id}")
def update_employee(
    employee_id: str,
    data: EmployeeUpdate,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)

    if data.name:
        emp.name = data.name
    if data.role:
        valid_roles = get_roles(current_business.business_type)
        if data.role not in valid_roles:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid role. Valid roles: {', '.join(valid_roles)}",
            )
        emp.role = data.role

    db.commit()
    return {"message": "Employee updated successfully"}


# ── STATUS ────────────────────────────────────────────────────────────────────

@router.post("/{employee_id}/inactive")
def mark_inactive(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    emp.status    = "inactive"
    emp.date_left = date.today()
    db.commit()
    return {"message": f"{employee_id} marked as inactive"}


@router.post("/{employee_id}/reactivate")
def reactivate(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    emp.status              = "active"
    emp.date_left           = None
    emp.consecutive_missing = 0
    db.commit()
    return {"message": f"{employee_id} reactivated successfully"}


# ── NOTES ─────────────────────────────────────────────────────────────────────

@router.get("/{employee_id}/notes")
def get_notes(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    notes = (
        db.query(OwnerNote)
        .filter(OwnerNote.employee_id == emp.id)
        .order_by(OwnerNote.created_at.desc())
        .all()
    )
    return [
        {"id": n.id, "note": n.note, "month": n.month, "year": n.year, "created_at": n.created_at}
        for n in notes
    ]


@router.post("/{employee_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(
    employee_id: str,
    data: NoteCreate,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    note = OwnerNote(employee_id=emp.id, note=data.note, month=data.month, year=data.year)
    db.add(note)
    db.commit()
    db.refresh(note)
    return {"id": note.id, "message": "Note added successfully"}


@router.delete("/{employee_id}/notes/{note_id}")
def delete_note(
    employee_id: str,
    note_id: int,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    note = db.query(OwnerNote).filter(
        OwnerNote.id          == note_id,
        OwnerNote.employee_id == emp.id,
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")

    db.delete(note)
    db.commit()
    return {"message": "Note deleted successfully"}


# ── DECISIONS ─────────────────────────────────────────────────────────────────

@router.get("/{employee_id}/decisions")
def list_decisions(
    employee_id: str,
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    emp = _get_emp_or_404(employee_id, current_business, db)
    rows = (
        db.query(Decision)
        .filter(Decision.employee_id == emp.id)
        .order_by(Decision.created_at.desc(), Decision.id.desc())
        .all()
    )
    return [_decision_out(d) for d in rows]


@router.post("/{employee_id}/decisions", status_code=status.HTTP_201_CREATED)
def record_decision(
    employee_id: str,
    data: DecisionCreate,
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business),
    db: Session = Depends(get_db),
):
    """Record the owner's final decision next to the system's suggestion.

    The suggestion and its confidence are snapshotted from the latest
    analysis, so the log stays accurate even after later uploads. Overriding
    the system requires a written reason.
    """
    emp = _get_emp_or_404(employee_id, current_business, db)
    latest = (
        db.query(Suggestion)
        .filter(Suggestion.employee_id == emp.id)
        .order_by(Suggestion.month.desc())
        .first()
    )

    if latest and data.final_decision != latest.suggestion and not data.reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A reason is required when your decision differs from the system suggestion.",
        )

    d = Decision(
        employee_id=emp.id,
        decided_by=current_user.id,
        month=latest.month if latest else None,
        system_suggestion=latest.suggestion if latest else None,
        system_confidence=latest.confidence_score if latest else None,
        final_decision=data.final_decision,
        reason=data.reason,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return _decision_out(d)
