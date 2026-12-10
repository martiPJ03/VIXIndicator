"""Columns shared by the candle tables."""

import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Numeric, Text, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

Price = Numeric(8, 3)


class OhlcMixin:
    """Columns shared by the intraday and daily candle tables."""

    @declared_attr.directive
    def __table_args__(cls):
        # A fresh constraint per table; the naming convention adds the table name.
        return (
            CheckConstraint(
                "low <= open AND low <= close AND open <= high AND close <= high",
                name="ohlc_range",
            ),
        )

    open: Mapped[Decimal] = mapped_column(Price)
    high: Mapped[Decimal] = mapped_column(Price)
    low: Mapped[Decimal] = mapped_column(Price)
    close: Mapped[Decimal] = mapped_column(Price)
    source: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
