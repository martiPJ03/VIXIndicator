"""Collector health (migrationPlan.md section 4)."""

import datetime as dt

from sqlalchemy import CheckConstraint, DateTime, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CollectorStatus(Base):
    """Single-row table (id=1) describing the collector's last run."""

    __tablename__ = "collector_status"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("status IN ('ok', 'error', 'running')", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    # NULL until the collector has run for the first time.
    last_attempt_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
