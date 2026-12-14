# VIX backend

FastAPI + PostgreSQL + a scheduled Yahoo Finance collector. The Flutter app reads
only from this API. Everything runs in Docker Desktop (WSL2 backend) on the host PC.

Services (`docker-compose.yml`, all `restart: unless-stopped`):

| Service    | Purpose                                              |
|------------|------------------------------------------------------|
| `postgres` | PostgreSQL 16, data in the named volume `pgdata`     |
| `api`      | uvicorn; runs `alembic upgrade head` on start        |
| `worker`   | APScheduler collector (one Yahoo call per cycle)     |

## First-time setup

1. Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` (and the matching
   password in `DATABASE_URL`). `.env` is git-ignored.
2. Start the stack: `docker compose up -d --build`
3. Check it: `curl http://localhost:8000/api/v1/health`
4. Seed history **once**, manually (never on a schedule, to avoid Yahoo rate limits):
   `docker compose run --rm worker python -m app.seed`

## Keeping it running on the PC

### Docker Desktop starts on login
Docker Desktop -> Settings -> General -> enable **Start Docker Desktop when you sign in**.
With `restart: unless-stopped`, the three containers come back automatically after a
reboot once Docker is up. (Windows must auto-login or you must sign in for Docker
Desktop to start.)

### The PC must not sleep
If the PC sleeps, the collector stops and the app shows the stale banner. In an
elevated PowerShell:

```powershell
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
```

Verify with `powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE`.

### Data lives outside OneDrive
Postgres uses the named volume `pgdata`, stored inside Docker's WSL2 disk image
(`%LOCALAPPDATA%\Docker\wsl\...`), not in this repo folder. OneDrive syncing a live
database directory can corrupt it, so never replace the volume with a bind mount
inside a OneDrive-synced path. Confirm:

```powershell
docker volume inspect vix-backend_pgdata
```

The `Mountpoint` must not be under `OneDrive`. Also check the repo itself is not
inside a OneDrive folder if you keep any bind mounts.

## Common commands

```powershell
docker compose ps                 # status and health
docker compose logs -f worker     # one provider call per cycle
docker compose restart worker
docker compose down               # stop (data kept); add -v to DELETE the database
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Tests use saved Yahoo fixtures; they never call Yahoo.
