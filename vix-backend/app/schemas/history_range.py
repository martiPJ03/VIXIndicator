"""Ranges a history request can ask for."""

from enum import StrEnum


class HistoryRange(StrEnum):
    DAY = "1d"
    WEEK = "1w"
    MONTH = "1m"
    YEAR = "1y"
    FIVE_YEARS = "5y"
