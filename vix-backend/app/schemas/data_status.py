"""How up to date the latest value is."""

from enum import StrEnum


class DataStatus(StrEnum):
    CURRENT = "current"
    DELAYED = "delayed"
    STALE = "stale"
    UNAVAILABLE = "unavailable"
