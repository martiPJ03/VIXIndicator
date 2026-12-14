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

## Public access with Cloudflare Tunnel

`cloudflared` makes an outbound connection to Cloudflare and exposes the API at a
public HTTPS URL. No router ports are opened, and the API port stays bound to
`127.0.0.1`. The same compose file works unchanged on a VPS.

### Quick test without account or domain
```powershell
docker compose --profile quicktunnel up -d
docker compose logs quicktunnel | Select-String trycloudflare
curl https://<printed-url>/api/v1/health
```
The URL is random and changes on every restart, so it is only for testing (build the
app with that URL in `API_BASE_URL`). Stop it with `docker compose --profile quicktunnel down`.
Do not run it together with the permanent `tunnel` profile.

### One-time setup (permanent URL)
1. Have a domain on Cloudflare (a free account is enough for the tunnel; the domain
   costs about 10 EUR/year). A stable URL requires a named tunnel, not a quick tunnel.
2. Cloudflare dashboard -> Zero Trust -> Networks -> Tunnels -> Create a tunnel
   (type *Cloudflared*). Copy the token.
3. Under *Public hostnames* add `api.<your-domain>` -> service `HTTP` `api:8000`.
4. Put the token in `.env` as `TUNNEL_TOKEN=...`.
5. `docker compose --profile tunnel up -d`
6. Check: `curl https://api.<your-domain>/api/v1/health`

### Why the fixed subnet
The `tunnel` container has the fixed address `172.28.0.10`. The API trusts
`X-Forwarded-For` only from that address (`FORWARDED_ALLOW_IPS`), so the 60/min
rate limit is per real client and cannot be bypassed by sending a forged header.
Never set `FORWARDED_ALLOW_IPS=*`.

### Flutter build
HTTPS needs no cleartext exception in Android:

```powershell
flutter build apk --release --dart-define=API_BASE_URL=https://api.<your-domain>
```

### Moving to a VPS
Copy `vix-backend/` and `.env`, run `docker compose --profile tunnel up -d`, and
restore a `pg_dump` of `vix_daily`. The tunnel and the public URL stay the same, so
the app needs no rebuild. Stop the tunnel on the PC first: two connectors with the
same token would split traffic between both machines.

### Security notes
- The API is public and read-only. `/docs` is also reachable; disable it in
  `app/main.py` if you do not want that.
- Optional: add a Cloudflare rate-limiting or WAF rule on the hostname.
