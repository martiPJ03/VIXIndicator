"""Per-client-IP rate limiting (API_CONTRACT.md section 7).

Behind a reverse proxy every request seems to come from the proxy, so the
limit would be shared by all users. Run uvicorn with `--proxy-headers` and
`--forwarded-allow-ips=<proxy address>` so it reads the real client address
from `X-Forwarded-For`, and only from that trusted proxy. Never use `*` when
the API port is reachable without the proxy: a client could then send its own
header and pick its own address.
"""

import math
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.api.errors import error_response
from app.config import get_settings

# One shared counter for all rate-limited endpoints, so the limit is per client.
RATE_LIMIT_SCOPE = "vix"

limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")


def current_limit() -> str:
    """Read on every request, so the setting is not frozen at import time."""
    return get_settings().rate_limit


async def handle_rate_limit_exceeded(request: Request, error: RateLimitExceeded) -> JSONResponse:
    return error_response(
        429,
        "rate_limited",
        "Too many requests.",
        headers={"Retry-After": str(_seconds_until_reset(request, error))},
    )


def _seconds_until_reset(request: Request, error: RateLimitExceeded) -> int:
    try:
        limit_item, arguments = request.state.view_rate_limit
        reset_time, _ = limiter.limiter.get_window_stats(limit_item, *arguments)
        return max(1, math.ceil(reset_time - time.time()))
    except Exception:
        # Waiting one whole window is always enough.
        return int(error.limit.limit.get_expiry())
