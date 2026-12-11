"""The interface for knowing when the VIX is being published."""

import datetime as dt
from typing import Protocol


class MarketCalendar(Protocol):
    """Both methods take a timezone-aware instant."""

    def is_open(self, instant: dt.datetime) -> bool:
        """Whether a session is in progress at `instant`."""
        ...

    def last_close(self, instant: dt.datetime) -> dt.datetime:
        """End of the most recent session that had finished by `instant`."""
        ...
