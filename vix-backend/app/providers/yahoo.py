"""Yahoo Finance chart API provider for ^VIX."""

import datetime as dt
import logging
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from app.candles import Candle, DailyCandle
from app.providers.provider_error import ProviderError
from app.providers.validators import (
    is_finite_number,
    keep_valid_candles,
    keep_valid_daily_candles,
)

logger = logging.getLogger(__name__)

SYMBOL = "^VIX"
USER_AGENT = "vix-indicator-backend/0.1 (personal project)"
DEFAULT_TIMEOUT_SECONDS = 10.0
PRICE_DECIMAL_PLACES = 3  # matches the Numeric(8, 3) price columns


class YahooProvider:
    name = "yahoo"

    def __init__(
        self,
        base_url: str = "https://query1.finance.yahoo.com",
        client: httpx.Client | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(
            timeout=timeout_seconds, headers={"User-Agent": USER_AGENT}
        )

    def fetch_intraday(self, range_text: str = "1d", interval: str = "1m") -> list[Candle]:
        result = self._fetch_result(range_text, interval)
        if result is None:
            return []
        candles = []
        for time_value, open_value, high, low, close in _rows(result):
            candles.append(
                Candle(
                    time_stamp=dt.datetime.fromtimestamp(time_value, dt.timezone.utc),
                    open=open_value,
                    high=high,
                    low=low,
                    close=close,
                )
            )
        candles.sort(key=lambda candle: candle.time_stamp)
        return keep_valid_candles(candles, dt.datetime.now(dt.timezone.utc))

    def fetch_daily(self, range_text: str = "5d") -> list[DailyCandle]:
        result = self._fetch_result(range_text, "1d")
        if result is None:
            return []
        exchange_zone = ZoneInfo(result.get("meta", {}).get("exchangeTimezoneName", "America/Chicago"))
        candles = []
        for time_value, open_value, high, low, close in _rows(result):
            local_date = dt.datetime.fromtimestamp(time_value, exchange_zone).date()
            candles.append(DailyCandle(local_date, open_value, high, low, close))
        candles.sort(key=lambda candle: candle.date)
        today = dt.datetime.now(exchange_zone).date()
        return keep_valid_daily_candles(candles, today)

    def _fetch_result(self, range_text: str, interval: str) -> dict | None:
        url = f"{self._base_url}/v8/finance/chart/{SYMBOL}"
        try:
            response = self._client.get(url, params={"range": range_text, "interval": interval})
        except httpx.HTTPError as error:
            raise ProviderError(f"Yahoo request failed: {error}", retryable=True) from error

        status = response.status_code
        if status == 429 or status >= 500:
            raise ProviderError(f"Yahoo returned HTTP {status}", retryable=True)
        if status == 404:
            return None  # Yahoo answers "no data" with 404 and an error body
        if status >= 400:
            raise ProviderError(f"Yahoo returned HTTP {status}")

        try:
            chart = response.json()["chart"]
            chart.get("result")  # fails unless chart is an object
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise ProviderError("Yahoo response is not a chart document") from error

        results = chart.get("result")
        if not results:
            error_body = chart.get("error")
            if error_body and error_body.get("code") != "Not Found":
                raise ProviderError(f"Yahoo error: {error_body}")
            return None
        return results[0]


def _rows(result: dict):
    """Yield (timestamp, open, high, low, close) for rows where every value is present.

    Yahoo returns null for candles that have not formed; those rows are skipped.
    """
    try:
        time_values = result.get("timestamp") or []
        quote = result["indicators"]["quote"][0]
        columns = [quote["open"], quote["high"], quote["low"], quote["close"]]
    except (KeyError, IndexError, TypeError) as error:
        raise ProviderError("Yahoo chart result has an unexpected shape") from error

    for index, time_value in enumerate(time_values):
        try:
            raw_values = [column[index] for column in columns]
        except IndexError:
            break
        if not all(is_finite_number(value) for value in raw_values) or not is_finite_number(time_value):
            continue
        yield (int(time_value), *(_to_price(value) for value in raw_values))


def _to_price(value: float) -> Decimal:
    return Decimal(str(round(value, PRICE_DECIMAL_PLACES)))
