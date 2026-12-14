# VIX API contract (v1)

What the backend serves and what the Flutter app can rely on. Example bodies
for every response are in [`tests/fixtures/api/`](tests/fixtures/api/), and both
the backend and Flutter tests use them. The response models are in
[`app/schemas/`](app/schemas/).

## 1. Conventions

- Base path: `/api/v1`. The host is configured in the app
  (`--dart-define=API_BASE_URL`).
- All endpoints are `GET`, need no authentication and return
  `application/json`.
- Unknown query parameters are ignored.
- Field names are `snake_case`. Every field listed here is always present; one
  with no value is `null`, never omitted.
- Prices are JSON numbers. A whole value may arrive with or without a decimal
  point, so Dart should parse them as `(value as num).toDouble()`.

| Endpoint | Purpose | `Cache-Control` | Rate limited |
| --- | --- | --- | --- |
| `GET /api/v1/vix/latest` | Latest value | `public, max-age=30` | yes |
| `GET /api/v1/vix/history` | Candles for a chart | `public, max-age=300` | yes |
| `GET /api/v1/health` | Service health | `no-store` | no |

Error responses are always sent with `Cache-Control: no-store`.

## 2. Timestamps and dates

- **Instants** (`timestamp`, `last_updated`, `last_attempt_at`,
  `last_success_at`) are ISO-8601 in UTC with a `Z` suffix, such as
  `2026-12-10T15:30:00Z`. They may include fractional seconds. Clients convert
  to local time for display.
- **Daily candles** carry `date` as `YYYY-MM-DD` instead of `timestamp`. It is
  the trading day at the exchange (`America/New_York`). Treat it as a calendar
  date and do not apply a timezone conversion, which could move it by a day.

## 3. `GET /api/v1/vix/latest`

No parameters.

```json
{
  "symbol": "VIX",
  "value": 17.42,
  "change": -0.38,
  "change_percent": -2.13,
  "previous_close": 17.8,
  "timestamp": "2026-12-10T15:30:00Z",
  "last_updated": "2026-12-10T15:32:05Z",
  "source": "yahoo",
  "status": "current",
  "is_stale": false
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `symbol` | string | Always `"VIX"`. |
| `value` | number | Close of the most recent intraday candle. |
| `change` | number or null | `value - previous_close`, rounded to 2 decimals. |
| `change_percent` | number or null | `change / previous_close * 100` (computed before rounding `change`), rounded to 2 decimals. `-2.13` means -2.13 %. |
| `previous_close` | number or null | Close of the last trading day before the one containing `timestamp`. |
| `timestamp` | instant | When the value was observed at the exchange. |
| `last_updated` | instant | When the backend last fetched it from the provider. |
| `source` | string | Data provider, currently `"yahoo"`. |
| `status` | string | `current`, `delayed`, `stale` or `unavailable`. |
| `is_stale` | boolean | `true` when `status` is `stale` or `unavailable`. |

`change`, `change_percent` and `previous_close` are all `null` together, when
there is no earlier daily close.

If the database holds no observations, the response is `503 data_unavailable`.

### Status

The VIX session is taken to be 03:15–16:15 `America/New_York` on weekdays,
excluding exchange holidays.

The age of the data is `reference - timestamp`, where `reference` is the current
time while the market is open, and the end of the last session while it is
closed. So data that reaches the close stays `current` over a weekend.

| Age | `status` | Suggested client behaviour |
| --- | --- | --- |
| 20 minutes or less | `current` | Show normally. |
| More than 20, up to 60 minutes | `delayed` | Show with a "delayed" notice. |
| More than 60 minutes | `stale` | Show with a warning; do not fire threshold alerts. |

The 60-minute limit is the `STALE_AFTER_MINUTES` setting. `unavailable` is
reserved: the server currently answers `503` instead, but clients should accept
it and treat it like `stale`.

## 4. `GET /api/v1/vix/history`

| Parameter | Required | Values |
| --- | --- | --- |
| `range` | yes | `1d`, `1w`, `1m` (one month), `1y`, `5y` |
| `interval` | no | `1m` (one minute), `5m`, `30m`, `1h`, `1d`. Defaults by range. |

### Range / interval matrix

| `range` | Window | Default `interval` | Allowed `interval` | Point type |
| --- | --- | --- | --- | --- |
| `1d` | 24 hours | `5m` | `1m`, `5m`, `30m`, `1h` | intraday |
| `1w` | 7 days | `30m` | `5m`, `30m`, `1h` | intraday |
| `1m` | 30 days | `1h` | `1h` | intraday |
| `1y` | 365 days | `1d` | `1d` | daily |
| `5y` | 1826 days | `1d` | `1d` | daily |

Any other pair is `422 invalid_range_interval`.

The window ends at the newest data point, not at the current time, so a chart
still has data while the market is closed.

### Response

```json
{
  "symbol": "VIX",
  "range": "1d",
  "interval": "5m",
  "data": [
    {"timestamp": "2026-12-10T15:25:00Z", "open": 17.51, "high": 17.58, "low": 17.44, "close": 17.47},
    {"timestamp": "2026-12-10T15:30:00Z", "open": 17.47, "high": 17.49, "low": 17.39, "close": 17.42}
  ],
  "last_updated": "2026-12-10T15:32:05Z"
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `symbol` | string | Always `"VIX"`. |
| `range` | string | The requested range. |
| `interval` | string | The interval used, including when it was defaulted. |
| `data` | array | Candles, oldest first. |
| `last_updated` | instant or null | When the backend last fetched the newest candle. `null` when `data` is empty. |

Each candle has numbers `open`, `high`, `low`, `close`, plus exactly one of:

- `timestamp` (intraday): the **start** of the interval. Intervals are aligned
  to the clock, so `30m` candles start at `:00` and `:30`.
- `date` (daily).

One response never mixes the two. There are no candles for times the market was
closed, so clients must not assume even spacing.

`data` holds at most **2000** points. If a query would return more, the server
merges neighbouring candles until it fits.

An empty database is not an error here: the response is `200` with `"data": []`.

## 5. `GET /api/v1/health`

```json
{
  "status": "ok",
  "database": "ok",
  "collector": {
    "status": "ok",
    "last_attempt_at": "2026-12-10T15:32:00Z",
    "last_success_at": "2026-12-10T15:32:05Z",
    "consecutive_failures": 0
  }
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `status` | string | `degraded` if the database cannot be read or the collector's status is `error`; otherwise `ok`. |
| `database` | string | `ok` or `error`. |
| `collector` | object or null | `null` when the database cannot be read. |
| `collector.status` | string or null | `running`, `ok` or `error`. `null` before the first run. |
| `collector.last_attempt_at` | instant or null | Start of the last run. |
| `collector.last_success_at` | instant or null | End of the last successful run. |
| `collector.consecutive_failures` | integer | Failed runs since the last success. |

The response is `200` whenever the API process can answer, including when
`status` is `degraded`. Callers must read the body.

## 6. Errors

Every non-2xx response has this body:

```json
{"error": {"code": "rate_limited", "message": "Too many requests."}}
```

Clients should branch on `code` or the HTTP status. `message` is for people and
its wording may change.

| HTTP | `code` | When |
| --- | --- | --- |
| 404 | `not_found` | Unknown path. |
| 405 | `method_not_allowed` | Method other than `GET`. |
| 422 | `invalid_parameter` | `range` is missing, or a parameter has an unknown value. |
| 422 | `invalid_range_interval` | Both values are known but not allowed together. |
| 429 | `rate_limited` | Rate limit exceeded. |
| 500 | `internal_error` | Unexpected failure. No internal details are included. |
| 503 | `data_unavailable` | `/vix/latest` has no observations yet. |
| 503 | `database_unavailable` | The database cannot be reached. |

## 7. Rate limiting

60 requests per minute per client IP by default (the `RATE_LIMIT` setting),
applied to the `/vix/` endpoints. A `429` response includes a `Retry-After`
header giving the number of seconds to wait.

## 8. Fixtures

In `tests/fixtures/api/`. History fixtures are shortened to a few candles.

| File | Response |
| --- | --- |
| `latest_current.json` | `200` latest, up to date |
| `latest_delayed.json` | `200` latest, delayed |
| `latest_stale.json` | `200` latest, stale |
| `latest_no_previous_close.json` | `200` latest, nothing to compare against |
| `history_1d.json`, `history_1w.json`, `history_1m.json` | `200` history, intraday |
| `history_1y.json`, `history_5y.json` | `200` history, daily |
| `history_empty.json` | `200` history, no data |
| `health_ok.json`, `health_degraded.json` | `200` health |
| `error_<code>.json` | Error body for that `code` |
