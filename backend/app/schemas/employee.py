from datetime import date
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import EmployeeId, Name, NoteText, Role, text


class EmployeeCreate(BaseModel):
    employee_id: EmployeeId
    name:        Name
    role:        Role

    @field_validator("employee_id")
    @classmethod
    def clean_id(cls, v: str) -> str:
        return v.upper()

    @field_validator("role")
    @classmethod
    def clean_role(cls, v: str) -> str:
        return v.lower().replace(" ", "_")


class EmployeeUpdate(BaseModel):
    name: Optional[Name] = None
    role: Optional[Role] = None


class EmployeeListItem(BaseModel):
    id:                 int
    employee_id:        str
    name:               str
    role:               str
    status:             str
    date_joined:        date
    date_left:          Optional[date]
    months_tracked:     int
    current_score:      Optional[float]
    current_suggestion: Optional[str]
    current_confidence: Optional[float]
    current_trend:      Optional[str]

    model_config = {"from_attributes": True}


class EmployeeDetailResponse(BaseModel):
    id:                 int
    employee_id:        str
    name:               str
    role:               str
    status:             str
    date_joined:        date
    date_left:          Optional[date]
    months_tracked:     int
    current_score:      Optional[float]
    current_suggestion: Optional[str]
    current_confidence: Optional[float]
    current_trend:      Optional[str]
    performance_history: List[Dict[str, Any]]
    suggestion_detail:   Optional[Dict[str, Any]]
    owner_notes:         List[Dict[str, Any]]
    auto_note:           Optional[str]

    model_config = {"from_attributes": True}


class NoteCreate(BaseModel):
    note:  NoteText
    month: Optional[str] = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")   # e.g. "2025-01"
    year:  Optional[int] = Field(None, ge=2000, le=2100)


class DecisionCreate(BaseModel):
    final_decision: str
    reason:         Optional[text(1000)] = None

    @field_validator("final_decision")
    @classmethod
    def valid_decision(cls, v: str) -> str:
        from app.models.decision import DECISION_OPTIONS
        v = v.strip()
        if v not in DECISION_OPTIONS:
            raise ValueError(f"Decision must be one of: {', '.join(DECISION_OPTIONS)}")
        return v

    @field_validator("reason", mode="before")
    @classmethod
    def blank_is_none(cls, v: Any) -> Any:
        return None if isinstance(v, str) and not v.strip() else v
