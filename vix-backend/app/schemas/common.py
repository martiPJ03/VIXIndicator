"""Types and constants shared by the schemas."""

import datetime as dt
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime

SYMBOL = "VIX"


def _to_utc(value: dt.datetime) -> dt.datetime:
    return value.astimezone(dt.timezone.utc)


# Rejects naive datetimes and converts any other offset to UTC.
UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
