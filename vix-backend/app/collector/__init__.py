"""Scheduled data collection."""

from app.collector.collection_cycle import run_once
from app.collector.run_result import RunResult

__all__ = ["RunResult", "run_once"]
