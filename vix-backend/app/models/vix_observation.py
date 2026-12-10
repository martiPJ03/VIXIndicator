"""Intraday candles (migrationPlan.md section 4)."""

import datetime as dt

from sqlalchemy import BigInteger, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.ohlc_mixin import OhlcMixin


class VixObservation(OhlcMixin, Base):
    """Intraday (1m/5m) candle."""

    __tablename__ = "vix_observations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # The unique constraint also provides the index used for range queries.
    time_stamp: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), unique=True)
