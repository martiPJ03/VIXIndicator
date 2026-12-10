Implementation Plan: VIX Backend Centralization

 Context

 migrationPlan.md (repo root, VIXIndicator/) defines the target: FastAPI + PostgreSQL + a scheduled Yahoo collector, with the Flutter app reading only from our API (CBOE dropped, user IP banned). This
 document breaks that into 1-hour steps, grouped by area. On approval, the first action is to save this content as VIXIndicator/implementationPlan.md (next to migrationPlan.md). No code is changed by this
 plan itself.

 Conventions: backend lives in VIXIndicator/vix-backend/ (outside OneDrive-synced data dirs for DB volumes). Every step ends with a concrete "Done when" check. Tests use saved Yahoo fixtures only, never live
 calls in loops.

 ---

 Section A: Database implementation

 A1 - Project skeleton and Postgres container (1h)
 - Create vix-backend/ with app/, tests/, requirements.txt (fastapi, uvicorn, sqlalchemy 2, psycopg, alembic, pydantic-settings, apscheduler, httpx, slowapi, pytest), .env.example, .gitignore (.env).
 - docker-compose.yml with only postgres (named volume, restart: unless-stopped); app/config.py (pydantic-settings: DATABASE_URL, YAHOO_BASE_URL, COLLECT_INTERVAL_MINUTES, STALE_AFTER_MINUTES, RATE_LIMIT,
   LOG_LEVEL).
 - Done when: docker compose up postgres runs and psql connects.

 A2 - SQLAlchemy models and db.py (1h)
 - app/db.py (engine, session factory), app/models.py: vix_observations (time_stamp timestamptz UNIQUE, OHLC numeric(8,3), fetched_at, source), vix_daily (date PK, OHLC, source, fetched_at), collector_status (single
   row id=1).
 - Done when: models import and metadata matches migrationPlan section 4.

 A3 - Alembic migration (1h)
 - alembic init, wire to config.py, autogenerate initial revision, add check constraints (low <= open/close <= high) and seed the collector_status row.
 - Done when: alembic upgrade head on empty DB creates all tables; downgrade base cleans up.

 A4 - Repository layer (repo.py) (1h)
 - Functions: upsert_observations (ON CONFLICT (time_stamp) DO UPDATE), upsert_daily, get_latest, get_previous_close, query_intraday(range, bucket) using date_bin, query_daily(range), delete_intraday_older_than(30d)
   with roll-up into vix_daily only when that day's row is missing, update_collector_status.
 - Done when: pytest against a Postgres container proves upsert idempotency, aggregation buckets and retention roll-up.

 Section B: API contract creation

 B1 - Pydantic schemas and error envelope (1h)
 - app/schemas.py: LatestResponse (symbol, value, change, change_percent, previous_close, timestamp, last_updated, source, status current|delayed|stale|unavailable, is_stale), HistoryResponse (symbol, range,
   interval, data points, last_updated), HealthResponse, ErrorEnvelope {error:{code,message}}.
 - Done when: schemas validate sample payloads in unit tests.

 B2 - Write the contract document + OpenAPI examples (1h)
 - vix-backend/API_CONTRACT.md (or rely on generated OpenAPI with examples): endpoints, range/interval matrix (1d->5m, 1w->30m, 1m/1y/5y->1d), 2000-point cap, status codes (404/503 empty DB, 422 invalid
   combos, 429), Cache-Control values, timestamp rules (UTC ISO-8601 for intraday, YYYY-MM-DD for daily).
 - Done when: Flutter and backend steps can both be implemented from this doc alone; JSON fixtures for each response saved in vix-backend/tests/fixtures/api/ (reused later by Flutter tests).

 Section C: Python web server (FastAPI)

 C1 - App skeleton, /health, Dockerfile (1h)
 - app/main.py (app factory, exception handlers producing the envelope, logging), app/api/vix_routes.py with /api/v1/health (DB ping + collector_status).
 - Dockerfile (single image) and compose services api (uvicorn, runs alembic upgrade head on start); no scheduler in this process.
 - Done when: curl localhost:8000/api/v1/health returns OK from the container.

 C2 - /vix/latest with staleness logic (1h)
 - Route plus staleness.py: market-hours aware (delayed > 20 min, stale > 60 min in hours; not stale on weekends/after last session close). Decide market calendar: start with a small hand-maintained holiday
   list behind an interface (swap for exchange_calendars later).
 - Done when: parametrized tests cover weekday open, after close, weekend, holiday, empty DB (404/503).

 C3 - /vix/history (1h)
 - Range/interval validation, intraday from vix_observations (date_bin), >=1m from vix_daily, downsample to <=2000 points, 422 on invalid combos.
 - Done when: tests per range return expected shape and counts.

 C4 - Rate limiting and caching headers (1h)
 - slowapi (default 60/min/IP, configurable), Cache-Control 30 s latest / 5 min history, trusted-proxy handling note.
 - Done when: test hits the limit and receives 429 with the envelope.

 C5 - Yahoo provider + validators (1h)
 - providers/base.py (MarketDataProvider protocol: fetch_intraday, fetch_daily), providers/yahoo.py for ^VIX chart API (plain descriptive User-Agent, timeout), null-candle skipping, validators (finite,
   low<=open/close<=high, 5<value<200, not future).
 - Save real Yahoo responses once as fixtures (including empty result, nulls); tests parse fixtures and mock 429/5xx.
 - Done when: parser tests pass with no network.

 C6 - Collector run_once (1h)
 - collector.py: advisory lock pg_try_advisory_lock, fetch intraday + today's daily, upsert, 3 retries with exponential backoff + jitter, status updates (ok|error|running, consecutive_failures); on failure
   keep last valid data.
 - Done when: tests show lock prevents concurrent runs, failure leaves data untouched and updates status.

 C7 - Worker process, seed and retention (1h)
 - worker.py (APScheduler, max_instances=1, coalesce=True, interval from config, nightly retention job), compose service worker; seed.py (one Yahoo range=5y&interval=1d call into vix_daily + ~30d of 5m
   intraday), run manually once.
 - Done when: docker compose up shows one provider call per cycle in logs; seed populates both tables.

 C8 - Backend acceptance tests (1h)
 - Concurrency test: N parallel API clients during a cycle -> assert exactly one provider request (counter on provider). Failure test: invalid YAHOO_BASE_URL -> API serves last value with is_stale=true, no
   nulls written.
 - Done when: full pytest green; verification items 1-3 of migrationPlan section 11 pass.

 Section D: Flutter modification

 D1 - Config, manifest, models (1h)
 - New lib/config/app_config.dart (--dart-define=API_BASE_URL). AndroidManifest.xml: add INTERNET, POST_NOTIFICATIONS; debug-only cleartext for 10.0.2.2 via network_security_config.xml (LAN-IP cleartext for
   release added in step E3 only if no HTTPS tunnel).
 - Add fromApiJson to lib/models/vix_data.dart (+ status/is_stale, change, change_percent) and lib/models/vix_history_point.dart (UTC -> .toLocal() for intraday, date-only for daily).
 - Done when: unit tests parse the saved API fixtures.

 D2 - VixService to backend (1h)
 - lib/services/vix_service.dart: call /api/v1/vix/latest with timeout, map errors, expose staleness; remove CBOE URL.
 - Done when: MockClient tests pass (ok, stale, 5xx, timeout).

 D3 - VixHistoryService to backend (1h)
 - lib/services/vix_history_service.dart: fetchHistory(ChartRange), small per-range SharedPreferences cache as offline fallback; delete CSV parsing, 12h cache and filterByTimeRange.
 - Done when: MockClient tests per range, cache fallback test.

 D4 - Home page integration (1h)
 - lib/screens/vix_home_page.dart: enable 1D (remove serviceRange == null disable), fetch on range change, mounted guard in _fetchVix, stale/delayed banner, error + retry state, pull-to-refresh. Reuse
   HistoryRangeStorageService, existing chart code.
 - Done when: emulator against local stack renders all five ranges.

 D5 - Background service and cleanup (1h)
 - lib/services/background_service.dart: use backend via VixService, skip alerts when stale, stop using IntradayHistoryStorageService. Delete intraday_history_storage_service.dart, intraday_point.dart,
   remaining CBOE references (grep cboe).
 - Done when: flutter analyze clean; no cdn.cboe.com strings remain.

 D6 - Flutter tests (1h)
 - Replace stale test/widget_test.dart with a widget test (stale banner, error/retry); consolidate model/service tests from D1-D3.
 - Done when: flutter test green.

 Section E: Deployment on the PC and end-to-end verification

 E1 - Compose hardening and Docker Desktop setup (1h)
 - All three services restart: unless-stopped; Docker Desktop start-on-login; powercfg /change standby-timeout-ac 0; confirm volume is outside OneDrive; document in vix-backend/README.md.

 E2 - Networking for the phone (1h)
 - Reserve PC LAN IP in router, Windows Firewall inbound TCP 8000 (private profile), network_security_config.xml cleartext only for that IP. Optional: Tailscale or Cloudflare Tunnel (decision for the user;
   never port-forward).
 - Done when: phone on Wi-Fi opens http://<PC-IP>:8000/api/v1/health.

 E3 - Backup, release build, final verification (1h)
 - Weekly pg_dump scheduled task to a folder outside OneDrive; test a restore. Build release APK with --dart-define=API_BASE_URL=..., confirm network access. Run migrationPlan section 11 checklist items 4-6
   (including PC reboot recovery and stale banner clearing).

 ---

 Totals and order

 Sections in dependency order: A (4h) -> B (2h) -> C (8h) -> D (6h) -> E (3h) = ~23 one-hour steps. B can run before C; D1-D3 can start once B2 fixtures exist (parallel with C), but D4 onward needs C1-C3
 running locally.

 Open decisions (affect steps, not blockers)

 - Market calendar: hand-maintained list vs exchange_calendars (C2).
 - Off-home access: LAN only vs Tailscale/Cloudflare (E2).
 - Optional timestamp-based chart x-axis: excluded from this plan; add as a step after D4 if wanted.

 Verification

 Per-step "Done when" checks, plus the end-to-end checklist in migrationPlan.md section 11 (steps C8 and E3 cover it).