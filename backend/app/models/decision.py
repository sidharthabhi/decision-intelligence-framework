from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# What the owner actually decided. The first three mirror the system's
# suggestions so overrides can be measured; the rest are common outcomes.
DECISION_OPTIONS = [
    "Hike",
    "Retain",
    "Under Review",
    "Promotion",
    "Training Plan",
    "Exit",
]


class Decision(Base):
    """The owner's final call for an employee, next to what the system suggested.

    The system only advises; this table records what a person decided and
    why, which keeps an audit trail and shows how often owners override it.
    """

    __tablename__ = "decisions"

    id:                Mapped[int]             = mapped_column(primary_key=True, index=True)
    employee_id:       Mapped[int]             = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    decided_by:        Mapped[Optional[int]]   = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    month:             Mapped[Optional[str]]   = mapped_column(String(7),  nullable=True)
    system_suggestion: Mapped[Optional[str]]   = mapped_column(String(50), nullable=True)
    system_confidence: Mapped[Optional[float]] = mapped_column(Float,      nullable=True)
    final_decision:    Mapped[str]             = mapped_column(String(50), nullable=False)
    reason:            Mapped[Optional[str]]   = mapped_column(Text,       nullable=True)
    created_at:        Mapped[DateTime]        = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    employee = relationship("Employee", back_populates="decisions")

    @property
    def is_override(self) -> bool:
        return bool(self.system_suggestion) and self.final_decision != self.system_suggestion
