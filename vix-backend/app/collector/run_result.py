"""Outcome of one collection cycle."""

import enum


class RunResult(enum.Enum):
    OK = "ok"
    ERROR = "error"
    SKIPPED = "skipped"  # another run holds the lock
