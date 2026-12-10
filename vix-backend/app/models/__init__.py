"""SQLAlchemy models.

Every model is imported here so that it is registered on Base.metadata
(which Alembic reads). Add new models to this file too.
"""

from app.models.base import Base
from app.models.collector_status import CollectorStatus
from app.models.vix_daily import VixDaily
from app.models.vix_observation import VixObservation

__all__ = ["Base", "CollectorStatus", "VixDaily", "VixObservation"]
