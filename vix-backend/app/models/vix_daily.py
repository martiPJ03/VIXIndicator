"""Daily candles (migrationPlan.md section 4)."""

import datetime as dt

from sqlalchemy import Date
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.ohlc_mixin import OhlcMixin


class VixDaily(OhlcMixin, Base):
    """Daily candle, kept indefinitely."""

    __tablename__ = "vix_daily"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
