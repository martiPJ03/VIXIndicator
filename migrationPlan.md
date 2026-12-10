# VIX Indicator – Backend Centralization Plan

## Context
The app currently calls external providers directly from every install. The goal is a small FastAPI + PostgreSQL backend with a scheduled collector, so all clients read from our API and the number of users never drives provider traffic. Planning only; no files are modified yet.

## 1. Current architecture assessment (from repo inspection)
- Flutter, plain `setState`, no state-management lib. Deps: `http`, `shared_preferences`, `fl_chart`, `workmanager`, `flutter_local_notifications`.
- **Provider is CBOE, not Yahoo.** `VixService` -> `cdn.cboe.com/.../delayed_quotes/quotes/_VIX.json` (`lib/services/vix_service.dart`). `VixHistoryService` -> `VIX_History.csv` (daily OHLC, full history), cached 12h in SharedPreferences, with client-side range filtering (`filterByTimeRange`).
- **1D chart is self-collected**: `IntradayHistoryStorageService` stores one point per ~55 min (max 24) from the background task. The 1D button is currently **disabled** in `vix_home_page.dart` (`serviceRange == null`).
- **Thresholds are only checked in the WorkManager background task** (`background_service.dart`, every 15 min, Android only). `VixHomePage` polls every 60 s but never checks thresholds.
- Chart uses index-based `FlSpot(i, close)`: no timestamps, no axes, no gaps for weekends/closures.
- Existing defects relevant to the migration: release Android manifest lacks `INTERNET` (only in debug manifest); no `mounted` check in `_fetchVix`; `test/widget_test.dart` is the stale counter template and fails; no iOS notification/background config.

## 2. Key findings that change the proposal
1. **CBOE is dropped entirely** (the user's IP was banned from the CBOE endpoints for frequent polling). The backend uses **Yahoo Finance only** for both intraday (`interval=1m/5m`) and daily history (`range=5y|max&interval=1d`, one call for seeding, then a small daily refresh). Everything sits behind one `MarketDataProvider` interface so another provider can be added later. Consequence: remove all `cdn.cboe.com` URLs from the Flutter app at cutover, and don't let the app hit CBOE during development either. Yahoo terms/redistribution rights must be verified (open question).
2. `VixData` needs `valueChange` and `valueChangePercent`; the proposed `/latest` lacks them. Add `previous_close`, `change`, `change_percent` to the response.
3. Existing models use local `DateTime` (`VixHistoryPoint.date`, `IntradayPoint.timestamp`). Backend returns UTC ISO-8601; the Flutter parser must call `.toLocal()` where shown. Daily points should keep calendar-date semantics (date-only, from `YYYY-MM-DD`) to avoid timezone shifts.
4. Intraday and daily points differ in shape: intraday = OHLC candles; the existing 1D path collapses to a single value. Reuse `VixHistoryPoint` for all ranges (rename `date` usage minimal: add optional `timestamp` alias or keep `date` as the field name, to avoid churn).
5. Background threshold checks run in a separate isolate and call `VixService` directly, so pointing `VixService` at the backend migrates them automatically. The 15-min WorkManager cadence still limits alert latency; server-side alerts/FCM remain out of scope.
6. The local intraday store becomes redundant once the backend serves `range=1d`; remove it after cutover.

## 3. Proposed final architecture
Flutter -> FastAPI (`/api/v1`) -> PostgreSQL <- Collector (APScheduler, 5 min) -> Yahoo Finance (intraday + daily). For the MVP all of this runs in Docker on the user's PC (section 9).

Simplification vs. the suggested layout: one deployable image, two processes from the same code base.
- `web` process: uvicorn serving the API; **no scheduler inside it**.
- `worker` process: single instance running APScheduler. This satisfies "collector never duplicated across replicas" by construction, with a Postgres advisory lock (`pg_try_advisory_lock`) as a second safeguard.

```
vix-backend/
  app/
    main.py              # FastAPI app, routers, rate limiter, error handlers
    config.py            # pydantic-settings, env vars
    api/vix_routes.py    # /latest, /history, /health
    schemas.py           # pydantic response models
    providers/base.py    # MarketDataProvider protocol (fetch_intraday, fetch_daily)
    providers/yahoo.py   # chart API parsing/validation (intraday + daily)
    db.py                # engine/session
    models.py            # SQLAlchemy models
    repo.py              # queries, upsert, retention, aggregation
    collector.py         # run_once() with lock, retry/backoff, status update
    worker.py            # APScheduler entrypoint (separate process)
    seed.py              # one-off historical backfill
  alembic/               # migrations
  tests/
  requirements.txt  Dockerfile  docker-compose.yml  .env.example
```
(Merged the suggested `services/`, `scheduler/`, `database/` folders; no `vix_service.py` layer needed as routes call `repo.py` directly.)

## 4. Database schema
`vix_observations` (intraday 1m/5m candles)
- `id` bigserial PK, `time_stamp` timestamptz NOT NULL **UNIQUE**, `open/high/low/close` numeric(8,3) NOT NULL, `fetched_at` timestamptz default now(), `source` text. Index on `time_stamp` (unique covers it).

`vix_daily` (separate table; daily OHLC from Yahoo `interval=1d`, kept indefinitely; today's row is upserted by the collector and finalized after the close)
- `date` date PK, `open/high/low/close`, `source`, `fetched_at`. Separate table avoids mixing granularities and makes retention trivial.

`collector_status` (single row, `id=1`)
- `last_attempt_at`, `last_success_at`, `last_error`, `status` (`ok|error|running`), `consecutive_failures`.

Inserts use `INSERT ... ON CONFLICT (time_stamp) DO UPDATE` (the latest candle of a minute may still be forming). Validation before write: finite numbers, `low <= open,close <= high`, 5 < value < 200, timestamp not in the future, null candles skipped (Yahoo returns nulls). Retention: nightly job deletes intraday older than 30 days; before deletion roll up the day into `vix_daily` only if that day's daily row is missing.

## 5. API contracts (`/api/v1`)
- `GET /vix/latest`: `{symbol, value, change, change_percent, previous_close, timestamp, last_updated, source, status: "current|delayed|stale|unavailable", is_stale}`. Staleness: market-hours aware. Delayed if age > 20 min during market hours, stale if > 60 min during hours, or if the last observation is older than the last expected session close (so weekends are not flagged stale). 404/503 with the error envelope if the DB is empty.
- `GET /vix/history?range=1d|1w|1m|1y|5y&interval=1m|5m|1h|1d`: default interval per range (1d->5m, 1w->30m, 1m->1d, 1y/5y->1d). Hard cap ~2000 points (server downsamples). Returns `{symbol, range, interval, data:[{timestamp|date, open, high, low, close}], last_updated}`. 1m/1w intraday served from `vix_observations` (aggregated in SQL via `date_bin`); >=1m from `vix_daily`. 422 on invalid combos.
- `GET /health`: DB + collector status (used by the host).
- Error envelope: `{error:{code,message}}`. Rate limiting via `slowapi` (e.g. 60/min/IP); behind a proxy, use the forwarded IP carefully. Short `Cache-Control` headers (e.g. 30 s on latest, 5 min on history).

## 6. Flutter changes
Modify (minimal):
- `lib/services/vix_service.dart`: call `{baseUrl}/api/v1/vix/latest` with a timeout; map to `VixData`; expose `status/is_stale`.
- `lib/services/vix_history_service.dart`: replace CSV fetch/parse/cache with `fetchHistory(ChartRange)`; keep a small per-range SharedPreferences cache as offline fallback; drop `filterByTimeRange`.
- `lib/models/vix_data.dart`, `vix_history_point.dart`: add `fromApiJson` factories; keep existing fields.
- `lib/screens/vix_home_page.dart`: enable 1D (remove `serviceRange == null` disable), fetch per range on selection, show stale/delayed banner and error/retry states, add `mounted` guard, add pull-to-refresh. Optionally use timestamp-based x-values so gaps render correctly (separate, optional step).
- `lib/services/background_service.dart`: stop using `IntradayHistoryStorageService`; fetch from backend; skip alerts when data is stale.
- `lib/main.dart`/`MainPage`: no structural change.
- `android/app/src/main/AndroidManifest.xml`: **add `INTERNET`** (+ `POST_NOTIFICATIONS`); required for release builds. For the self-hosted MVP also add `android:networkSecurityConfig` pointing to a config that allows cleartext HTTP only for the PC's LAN IP (skip if using a Cloudflare HTTPS URL).
- New `lib/config/app_config.dart`: base URL via `--dart-define=API_BASE_URL`.
- Delete after cutover: `intraday_history_storage_service.dart`, `intraday_point.dart`, CBOE URLs.
- Replace `test/widget_test.dart` with real unit tests.
Reuse unchanged: `ThresholdStorageService`, `HistoryRangeStorageService`, `NotificationsService`, `ThresholdsPage`, chart code.

## 7. Implementation phases
1. **Foundation**: repo `vix-backend`, FastAPI skeleton, config, SQLAlchemy models + Alembic migration, docker-compose (api, worker, postgres), `.env.example`, `/health`.
2. **Ingestion**: provider interface; Yahoo implementation (intraday + daily) with fixtures; validators; `collector.run_once` (advisory lock, timeout, 3 retries with exponential backoff + jitter, status updates); APScheduler worker (`max_instances=1`, `coalesce=True`); `seed.py` backfilling `vix_daily` with a single Yahoo `range=5y&interval=1d` request (run once, manually, never on a schedule) plus ~30d of Yahoo intraday (Yahoo 1m is limited to ~7 days per request and ~30 days overall, so seed 5m for the remainder); retention job.
3. **API**: schemas, `/latest`, `/history`, staleness logic, validation, rate limiting, error envelope, caching headers.
4. **Flutter integration**: items in section 6, behind a single base-URL config; manual test on emulator against the local docker stack (Android emulator uses `10.0.2.2`, which needs cleartext in debug only).
5. **Testing + local deployment**: see below; deploy = `docker compose up -d` on the PC (section 9), firewall rule, reserved LAN IP, power plan, backup task.

## 8. Testing strategy
- Backend (pytest, Postgres via docker/testcontainers): provider parsers against saved Yahoo fixtures (including null candles, empty result, HTTP 429/5xx); validator edge cases; upsert idempotency; staleness across weekday/weekend/holiday; history range/interval validation and downsampling; rate-limit 429; collector failure keeps last valid data; advisory lock prevents concurrent runs.
- Acceptance check for "one Yahoo call per cycle": run N concurrent API clients (e.g. `hey`/locust) for a cycle and assert via a counter/log on the provider that exactly one request was made.
- Flutter: unit tests for `fromApiJson`, `VixService`/`VixHistoryService` with `MockClient` (`http/testing.dart`), a widget test for the stale banner and error states; fix/replace `widget_test.dart`.

## 9. Deployment strategy (MVP: self-hosted on the user's Windows PC, $0)
**Decision:** for the MVP the whole stack runs on the user's own PC via Docker Desktop (WSL2 backend) using the same `docker-compose.yml` (api, worker, postgres). Because it is the same image and compose file, moving to a VPS or Render later is a config change, not a rewrite.

- **Run:** `docker compose up -d` with `restart: unless-stopped` on all services; enable Docker Desktop "Start when you sign in". Postgres data lives in a named volume (not in OneDrive: do not place the repo's volume/data dir inside the OneDrive-synced folder, since sync can corrupt DB files).
- **Env vars:** `DATABASE_URL`, `YAHOO_BASE_URL`, `COLLECT_INTERVAL_MINUTES`, `STALE_AFTER_MINUTES`, `RATE_LIMIT`, `LOG_LEVEL`. Kept in a git-ignored `.env`; no secrets in the app or in git.
- **PC must stay awake:** set the Windows power plan to never sleep/hibernate while plugged in (`powercfg /change standby-timeout-ac 0`). If the PC is off or asleep the collector stops, data goes stale, and the app shows the stale banner. Gaps in intraday data are expected and accepted for the MVP.
- **Reaching the API from the phone (pick one):**
  1. *Same Wi-Fi only (default):* app uses `http://<PC-LAN-IP>:8000`. Give the PC a static/reserved IP in the router. Add a Windows Firewall inbound rule for TCP 8000 (private profile only). Android release builds block cleartext HTTP, so add a `network_security_config.xml` that permits cleartext only for the LAN host/IP (not globally).
  2. *Away from home (optional, free):* Tailscale (private, phone and PC on the same tailnet) or a Cloudflare Tunnel (public HTTPS URL, no port forwarding). Either gives a stable URL and removes the cleartext issue for Cloudflare. Do not port-forward the router directly.
- **Background alerts caveat:** the WorkManager task runs on the phone and also needs to reach the API; with option 1 alerts only work on the home network. Option 2 fixes this.
- **Migrations/seed:** run `alembic upgrade head` on container start; run `seed.py` once manually.
- **Backups:** weekly `pg_dump` via a scheduled task to a folder outside OneDrive (or a copy to external disk). Intraday data is disposable; `vix_daily` is the data worth keeping.
- **Yahoo traffic:** requests come from the home IP at one call per 5 min plus the single seed run, which is far below what triggered the CBOE ban. Do not run the seed repeatedly, and tests must use fixtures.
- **Release build:** `--dart-define=API_BASE_URL=http://<PC-LAN-IP>:8000` (or the Tailscale/Cloudflare URL). Android emulator uses `http://10.0.2.2:8000`.
- **Later migration path (post-MVP):** a ~$5/month VPS running the same compose file, or Render (about $15-25/month). Not needed until others use the app or 24/7 uptime matters.

## 10. Risks and unresolved questions
- **Single-provider risk**: with CBOE out, Yahoo is the only source. Mitigations: polite request rate (one call per 5 min), identifying User-Agent, last-valid-data preservation, stale flag, and the provider interface for a later swap. Also keep the 1D/daily Yahoo calls minimal and cache responses to avoid repeating the IP ban we hit with CBOE; dev/tests must use saved fixtures, not live calls.
- **Terms/licensing**: Yahoo's chart API is unofficial; redistribution rights are unverified. Fine for a personal MVP, a blocker for commercial public distribution. Provider abstraction is the mitigation.
- Yahoo may rate-limit or change format without notice (a single server-side client at 5 min is low risk; send a plain descriptive User-Agent, no evasion).
- Yahoo intraday history is limited (~7 days at 1m, ~60 days at 5m), which bounds backfill.
- VIX trading hours and holidays: need a small market calendar (CBOE VIX hours ~03:15-16:15 ET weekdays plus the NYSE/CBOE holidays) for staleness and gap logic. Using a library such as `exchange_calendars` vs. a small hand-maintained list is undecided.
- Background alerts are still client-side, Android-only, every 15 min, with no alert deduplication. A known limitation until the server-side/FCM phase.
- Switching to timestamp-based chart x-axis is optional but changes chart code; decide whether it is in scope.
- **Self-hosting risks (MVP):** availability equals PC uptime (sleep, reboot, Windows Update, home internet outage all create data gaps and stale data); a dynamic home IP/changing LAN IP breaks the app unless reserved or a tunnel is used; the API is reachable only on the LAN unless a tunnel is set up; no automatic failover. Accepted for the MVP.
- Cost: $0 for the MVP (own PC, electricity aside). Later VPS about $5/month or Render about $15-25/month; confirm the budget when moving off the PC.
- Decisions for the user: when to move off the PC, whether to add Tailscale/Cloudflare for off-home access, the data-rights stance, and whether 1W should be intraday or 1h aggregated.

## 11. Verification (end to end, after implementation)
1. `docker compose up`; confirm the collector logs one Yahoo call per 5-min cycle and `collector_status` updates.
2. `curl /api/v1/vix/latest` and `/history?range=...` for every range; check the invalid-param 422s and 429 rate limit.
3. Stop the network to Yahoo (invalid base URL): API keeps returning the last value with `is_stale=true`; no nulls written.
4. Run the Flutter app on an emulator against the local API: all five ranges render, the stale banner appears, retry works, background threshold notification fires using backend data.
5. Run `pytest` and `flutter test`; build a release APK and confirm network access works (`INTERNET` permission).
6. Self-hosting checks: from a physical phone on the same Wi-Fi, open `http://<PC-LAN-IP>:8000/api/v1/health`; reboot the PC and confirm Docker and all three containers come back on their own; confirm the collector resumes and the stale banner clears; verify a `pg_dump` backup restores.