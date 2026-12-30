from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RevokedSession(Base):
    """A login that was ended by logging out, kept until its tokens expire."""

    __tablename__ = "revoked_sessions"

    sid:        Mapped[str]      = mapped_column(String(32), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
