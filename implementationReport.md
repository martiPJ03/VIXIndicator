# Informe de implementación del backend VIX (Secciones A, B y C)

Este documento describe, paso a paso, qué se ha construido en las secciones **A (base de datos)**, **B (contrato de la API)** y **C (servidor web Python/FastAPI)** de [`implementationPlan.md`](implementationPlan.md). Para cada paso se explica el objetivo, cómo se ha llevado a cabo, qué archivos lo contienen y cómo se verifica. Las secciones D (Flutter) y E (despliegue) aún no se han implementado y no se tratan aquí.

Todo el código vive en [`vix-backend/`](vix-backend/). Las rutas del documento son relativas a esa carpeta salvo que se indique lo contrario.

---

## 0. Visión general

### 0.1 Qué problema resuelve

La app Flutter descargaba los datos del VIX directamente de CBOE y la IP del usuario fue bloqueada. El objetivo ([`migrationPlan.md`](migrationPlan.md)) es centralizar el acceso: un único proceso del backend consulta a Yahoo Finance, guarda los datos en PostgreSQL y la app solo habla con nuestra API.

### 0.2 Arquitectura resultante

```
                 ┌────────────────────┐
 Yahoo Finance ◄─┤  worker (APScheduler)│   único proceso que llama al proveedor
                 │  app/worker.py      │
                 └─────────┬──────────┘
                           │ upsert (advisory lock + reintentos)
                           ▼
                 ┌────────────────────┐
                 │ PostgreSQL 16       │  vix_observations / vix_daily / collector_status
                 └─────────▲──────────┘
                           │ solo lecturas
                 ┌─────────┴──────────┐
 App Flutter ───►│  api (FastAPI)      │  /api/v1/vix/latest · /vix/history · /health
                 │  app/main.py        │
                 └────────────────────┘
```

Decisión clave: **la API nunca llama al proveedor**. Da igual cuántos clientes lean, el número de peticiones a Yahoo es siempre una por ciclo del worker. Esto se comprueba explícitamente en C8.

### 0.3 Mapa del código

| Carpeta / archivo | Contenido | Paso |
| --- | --- | --- |
| `docker-compose.yml`, `Dockerfile`, `.env.example`, `requirements.txt` | Infraestructura y dependencias | A1, C1, C7 |
| `app/config.py` | Configuración (pydantic-settings) | A1 |
| `app/db.py` | Engine y sesiones | A2 |
| `app/models/` | Modelos SQLAlchemy | A2 |
| `alembic/` | Migraciones | A3 |
| `app/candles/` | Dataclasses de velas (`Candle`, `DailyCandle`) | A4 |
| `app/repo.py` | Capa de repositorio | A4 |
| `app/schemas/` | Modelos Pydantic de la API | B1 |
| `API_CONTRACT.md`, `tests/fixtures/api/` | Contrato y fixtures JSON | B2 |
| `app/main.py`, `app/api/` | Fábrica de la app, rutas, errores, rate limit | C1–C4 |
| `app/staleness.py`, `app/market_calendar/` | Lógica de obsolescencia y calendario | C2 |
| `app/history.py` | Reglas rango/intervalo y downsampling | C3 |
| `app/providers/` | Proveedor Yahoo y validadores | C5 |
| `app/collector/` | Ciclo de recolección | C6 |
| `app/worker.py`, `app/seed.py` | Proceso programado y carga inicial | C7 |
| `tests/` | Suite de pruebas | todos |

### 0.4 Convenciones del proyecto aplicadas

[`CLAUDE.md`](CLAUDE.md) fija tres reglas que se han seguido en todo el código:

- **Nombres descriptivos**, sin abreviaturas: `time_stamp` en lugar de `ts`. Esto motivó la migración `0002` (ver A3) y el refactor del commit `30271d4`.
- **Una clase por archivo**, agrupadas en paquetes que reexportan desde `__init__.py`. Por eso `app/models/`, `app/schemas/`, `app/candles/`, `app/collector/`, `app/providers/` y `app/market_calendar/` son paquetes con un archivo por clase. El plan hablaba de `models.py`, `schemas.py` y `collector.py` como archivos únicos; se han convertido en paquetes por esta regla.
- **Todo en `main`**, sin ramas.

---

# Sección A: Base de datos

## A1 – Esqueleto del proyecto y contenedor Postgres

**Objetivo.** Tener una carpeta de proyecto instalable, una base de datos PostgreSQL local reproducible y una forma centralizada de leer la configuración.

**Implementación.**

- **Dependencias** en [`requirements.txt`](vix-backend/requirements.txt): `fastapi`, `uvicorn[standard]`, `sqlalchemy>=2`, `psycopg[binary]` (driver psycopg 3), `alembic`, `pydantic-settings`, `apscheduler>=3.10,<4` (se fija la serie 3 porque la 4 cambia la API), `httpx`, `slowapi` y `pytest`. Además `tzdata`: en Windows el módulo `zoneinfo` no trae base de datos de zonas horarias, y el backend depende de `America/New_York` (comentario en la línea 10 del archivo).
- **Variables de entorno** en [`.env.example`](vix-backend/.env.example): credenciales de Postgres, `DATABASE_URL`, `YAHOO_BASE_URL`, `COLLECT_INTERVAL_MINUTES`, `STALE_AFTER_MINUTES`, `RATE_LIMIT`, `LOG_LEVEL`. El `.env` real está en [`.gitignore`](vix-backend/.gitignore) para que nunca se suban credenciales.
- **Postgres en Docker** ([`docker-compose.yml`](vix-backend/docker-compose.yml), servicio `postgres`):
  - Imagen `postgres:16-alpine`, `restart: unless-stopped`.
  - La contraseña es obligatoria: `${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}` hace fallar `docker compose` con un mensaje claro si falta.
  - Puerto publicado solo en loopback (`127.0.0.1:5432:5432`), de modo que la base de datos no es accesible desde la red local.
  - Volumen con nombre `pgdata`. Vive en el almacenamiento WSL2 de Docker, **fuera de OneDrive**, como exigía el plan (OneDrive corrompe los ficheros de una base de datos viva).
  - `healthcheck` con `pg_isready`, usado después por `depends_on: condition: service_healthy`.
- **Configuración** en [`app/config.py`](vix-backend/app/config.py): clase `Settings` (`pydantic_settings.BaseSettings`) con `database_url` obligatorio y el resto con valores por defecto (`collect_interval_minutes=5`, `stale_after_minutes=60`, `rate_limit="60/minute"`, `log_level="INFO"`). `get_settings()` está decorada con `@lru_cache`, así que se lee una sola vez; los tests limpian esa caché cuando necesitan cambiar el entorno (`tests/conftest.py`).

**Hecho cuando:** `docker compose up postgres` arranca y `psql` conecta.

---

## A2 – Modelos SQLAlchemy y `db.py`

**Objetivo.** Representar en Python las tres tablas definidas en la sección 4 de `migrationPlan.md` y disponer de un motor/sesión reutilizables.

**Implementación.**

- [`app/db.py`](vix-backend/app/db.py):
  - `get_engine()` y `get_session_factory()` se crean de forma **perezosa** (`@lru_cache`) para que importar los modelos no exija tener `DATABASE_URL` definido.
  - El motor usa `pool_pre_ping=True` (sustituye conexiones muertas, p. ej. tras reiniciar Postgres) y `connect_timeout=5` s (sin él, una petición puede colgarse minutos si el servidor no responde).
  - `sessionmaker(..., expire_on_commit=False)` evita recargas inesperadas tras `commit`.
  - `get_session()` es la dependencia de FastAPI: una sesión por petición.
- [`app/models/base.py`](vix-backend/app/models/base.py): `Base` con una **naming convention** determinista (`pk_`, `uq_`, `ck_`, `fk_`, `ix_`). Es importante porque Alembic referencia constraints por nombre; sin convención los nombres los asigna Postgres y las migraciones serían frágiles. Por ejemplo, el nombre de la constraint única de `time_stamp` es `uq_vix_observations_time_stamp`.
- [`app/models/ohlc_mixin.py`](vix-backend/app/models/ohlc_mixin.py): `OhlcMixin` con las columnas comunes a velas intradía y diarias: `open`, `high`, `low`, `close` como `Numeric(8, 3)` (exactitud decimal, sin errores de coma flotante), `source` y `fetched_at` (`server_default=now()`). Añade la `CheckConstraint` `low <= open AND low <= close AND open <= high AND close <= high` mediante `@declared_attr.directive`, que crea una constraint nueva por tabla (una constraint no puede compartirse entre tablas).
- [`app/models/vix_observation.py`](vix-backend/app/models/vix_observation.py): `VixObservation` (`vix_observations`) con `id BigInteger` PK y `time_stamp timestamptz UNIQUE`. La unicidad es la clave de la idempotencia (A4) y su índice sirve también para las consultas por rango.
- [`app/models/vix_daily.py`](vix-backend/app/models/vix_daily.py): `VixDaily` (`vix_daily`) con `date` como PK.
- [`app/models/collector_status.py`](vix-backend/app/models/collector_status.py): `CollectorStatus`, tabla de **una sola fila** garantizada por `CHECK (id = 1)`; `status` restringido a `ok | error | running` y `consecutive_failures` con default 0. Las columnas de fechas son `NULL` hasta la primera ejecución del colector.
- [`app/models/__init__.py`](vix-backend/app/models/__init__.py): importa todos los modelos para registrarlos en `Base.metadata`, que es lo que lee Alembic.

**Hecho cuando:** los modelos se importan y el metadata coincide con la sección 4 del plan de migración.

---

## A3 – Migración Alembic

**Objetivo.** Crear el esquema de forma versionada y repetible, incluyendo las constraints y la fila inicial de `collector_status`.

**Implementación.**

- [`alembic/env.py`](vix-backend/alembic/env.py) toma la URL de `get_settings().database_url` (no del `alembic.ini`), de modo que la base de datos se configura en un único sitio. Usa `Base.metadata` como `target_metadata` para el autogenerado, y `NullPool` en modo online para que la migración no deje conexiones abiertas.
- [`0001_initial_schema.py`](vix-backend/alembic/versions/0001_initial_schema.py): generada con autogenerate y ajustada a mano. Crea `collector_status`, `vix_daily` y `vix_observations` con sus constraints (`ck_*_ohlc_range`, `ck_collector_status_single_row`, `ck_collector_status_status_valid`, claves primarias y la unique). Al final ejecuta `INSERT INTO collector_status (id) VALUES (1)`: la fila única se siembra aquí para que el colector **solo la actualice** y nunca tenga que decidir si insertar. El `downgrade` elimina las tres tablas.
- [`0002_rename_ts_to_time_stamp.py`](vix-backend/alembic/versions/0002_rename_ts_to_time_stamp.py): tras adoptar la regla de nombres descriptivos de `CLAUDE.md`, se renombra `vix_observations.ts` → `time_stamp` **con una migración nueva** en lugar de editar la `0001` (una migración ya aplicada nunca debe reescribirse). Además renombra la constraint única (`uq_vix_observations_ts` → `uq_vix_observations_time_stamp`) para que siga la naming convention. La función `_rename` es simétrica y sirve para `upgrade` y `downgrade`.

**Hecho cuando:** `alembic upgrade head` sobre una BD vacía crea todo, y `alembic downgrade base` lo limpia. La fixture `engine` de [`tests/conftest.py`](vix-backend/tests/conftest.py) ejercita el `upgrade head` en cada sesión de tests.

---

## A4 – Capa de repositorio (`repo.py`)

**Objetivo.** Concentrar todo el SQL en un solo módulo: escrituras idempotentes, lecturas para la API, agregación por buckets y retención con *roll-up*.

**Principio de diseño.** Todas las funciones reciben una `Session` y **no hacen commit**; lo decide quien llama. Así varias operaciones pueden compartir una transacción (el colector escribe velas y estado en la misma).

**Tipos de entrada/salida.** [`app/candles/`](vix-backend/app/candles/) define `Candle` (intradía, `time_stamp` con zona horaria) y `DailyCandle` (`date`) como `dataclass(frozen=True)`. Son valores puros, independientes de SQLAlchemy, lo que permite que proveedor, colector y repositorio se comuniquen sin depender de los modelos de BD.

**Funciones de [`app/repo.py`](vix-backend/app/repo.py).**

| Función | Qué hace y cómo |
| --- | --- |
| `upsert_observations` / `upsert_daily` | Delegan en `_upsert`: `INSERT ... ON CONFLICT (clave) DO UPDATE` (dialecto `postgresql.insert`) actualizando OHLC, `source` y `fetched_at = now()`. Antes de enviar, deduplica el lote en un diccionario por clave, porque Postgres rechaza una sentencia que toque la misma fila dos veces ("ON CONFLICT DO UPDATE command cannot affect row a second time"); se conserva la última vela. Devuelve cuántas velas distintas escribió. Actualizar en conflicto (en vez de ignorar) es necesario porque la vela en formación cambia en cada ciclo. |
| `get_latest` | Última `VixObservation` por `time_stamp DESC LIMIT 1`. Usa `populate_existing=True` para no devolver un objeto cacheado y desfasado en la sesión. |
| `get_previous_close` | Cierre de la última vela diaria **anterior al día de trading** que contiene el instante de referencia. El día se calcula en la zona del exchange (`_trading_date` = `CAST(timezone('America/New_York', ts) AS date)`), no en UTC: de lo contrario una vela de las 21:00 ET caería en el "día siguiente" UTC. |
| `query_intraday(time_range, bucket)` | Agrega las velas de 5 min en velas de `bucket`. Usa `date_bin(bucket, time_stamp, origen)` con origen fijo `2000-01-01 UTC`, de modo que los buckets de 30 min empiezan siempre en :00 y :30. Dentro de cada bucket: `open` = primer `open` por orden de tiempo, `high` = `max`, `low` = `min`, `close` = último `close`. "Primero/último" se obtienen con `array_agg(... ORDER BY ...)[1]` (helper `_first`). La ventana termina en la **última observación**, no en `now()`, para que el gráfico tenga datos con el mercado cerrado. |
| `query_daily(time_range)` | Velas diarias de la ventana que termina en la última fecha almacenada, ordenadas. Lista vacía si no hay datos. |
| `delete_intraday_older_than(age=30d)` | Retención con roll-up (ver abajo). |
| `get_collector_status` | Devuelve la fila única; lanza `NoResultFound` con un mensaje accionable si falta. |
| `update_collector_status(status, error=)` | `running` → `last_attempt_at = now()`. `ok` → `last_success_at = now()`, borra `last_error` y pone `consecutive_failures = 0`. `error` → guarda el error e **incrementa atómicamente** el contador en SQL (`consecutive_failures + 1`, sin leer-modificar-escribir). `last_error` se conserva hasta el siguiente éxito. Un estado desconocido lanza `ValueError`; si la fila no existe, `RuntimeError`. |

**Retención con roll-up (`delete_intraday_older_than`).** Es la parte más delicada:

1. El corte se calcula como medianoche **local del exchange** de `now - age` (`date_trunc('day', timezone(NY, now-age))` y de vuelta a timestamptz). Así solo se borran **días de trading completos**; un roll-up nunca resume un día a medias.
2. Un `INSERT ... SELECT` agrupa por día de trading las observaciones anteriores al corte (open = primera, high = máx., low = mín., close = última) con `source = 'rollup'` (constante `ROLLUP_SOURCE`).
3. `ON CONFLICT (date) DO NOTHING`: **si ya existe la fila diaria** (por ejemplo la oficial de Yahoo) **no se toca**. El roll-up solo rellena huecos.
4. Se borran las observaciones anteriores al corte y se devuelve `rowcount`.

Es idempotente: repetirla no cambia nada porque ya no quedan observaciones antiguas.

**Pruebas** ([`tests/test_repo.py`](vix-backend/tests/test_repo.py), contra un Postgres real):
- Idempotencia del upsert, actualización de una vela en formación, deduplicación dentro de un lote y lote vacío.
- `get_latest` / `get_previous_close` (salta el día actual; usa la fecha del exchange, no UTC).
- Agregación por buckets (OHLC correcto), ventana anclada a la última observación y filtrado/orden diario.
- Retención: roll-up antes de borrar, respeto de filas diarias existentes, solo días completos e idempotencia.
- Estado del colector: acumulación/reseteo de fallos y rechazo de estados desconocidos por la CHECK.

**Infraestructura de test.** [`tests/conftest.py`](vix-backend/tests/conftest.py) crea (si no existe) una base `<db>_test` en el mismo servidor, ejecuta `alembic upgrade head` sobre ella y nunca toca los datos de desarrollo. La fixture `session` envuelve cada test en una transacción con *savepoint* que se revierte al terminar, así que los tests no se ensucian entre sí.

**Hecho cuando:** pytest contra Postgres demuestra idempotencia, buckets y roll-up.

---

# Sección B: Contrato de la API

## B1 – Esquemas Pydantic y envoltorio de error

**Objetivo.** Definir en código la forma exacta de cada respuesta y que sea validable, antes de escribir ninguna ruta.

**Implementación** (paquete [`app/schemas/`](vix-backend/app/schemas/), una clase por archivo):

- [`common.py`](vix-backend/app/schemas/common.py): `SYMBOL = "VIX"` y `UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]`. Rechaza datetimes *naive* y convierte cualquier offset a UTC, de modo que **ningún timestamp puede salir sin zona o en otra zona**.
- [`data_status.py`](vix-backend/app/schemas/data_status.py): `DataStatus` (`StrEnum`): `current`, `delayed`, `stale`, `unavailable`.
- [`latest_response.py`](vix-backend/app/schemas/latest_response.py): `LatestResponse` con `symbol`, `value`, `change`, `change_percent`, `previous_close` (los tres últimos opcionales), `timestamp`, `last_updated`, `source`, `status`. `is_stale` es un `@computed_field` derivado de `status` (verdadero para `stale` y `unavailable`), por lo que **ambos campos nunca pueden contradecirse**.
- [`history_range.py`](vix-backend/app/schemas/history_range.py) y [`history_interval.py`](vix-backend/app/schemas/history_interval.py): enums de rangos (`1d, 1w, 1m, 1y, 5y`) e intervalos (`1m, 5m, 30m, 1h, 1d`). Se documenta que `1m` significa un minuto como intervalo y un mes como rango.
- [`ohlc_point.py`](vix-backend/app/schemas/ohlc_point.py), [`intraday_point.py`](vix-backend/app/schemas/intraday_point.py), [`daily_point.py`](vix-backend/app/schemas/daily_point.py): `OhlcPoint` con `extra="forbid"`, base de `IntradayPoint` (`timestamp`) y `DailyPoint` (`date`). Prohibir claves extra evita que un punto diario se valide como intradía o viceversa dentro de la unión.
- [`history_response.py`](vix-backend/app/schemas/history_response.py): `HistoryResponse` con `data: list[IntradayPoint] | list[DailyPoint]` y `last_updated` nulo si no hay datos.
- [`health_response.py`](vix-backend/app/schemas/health_response.py) y [`collector_health.py`](vix-backend/app/schemas/collector_health.py): `HealthResponse` (`ok|degraded`, `database ok|error`, `collector` o `null`). El texto del error del colector **no se expone** por la API (queda en BD y logs).
- [`error_envelope.py`](vix-backend/app/schemas/error_envelope.py) y [`error_detail.py`](vix-backend/app/schemas/error_detail.py): `{"error": {"code", "message"}}`.
- Cada modelo incluye `json_schema_extra` con ejemplos, que acaban en el OpenAPI generado (`/docs`).

**Hecho cuando:** los esquemas validan payloads de ejemplo en [`tests/test_schemas.py`](vix-backend/tests/test_schemas.py): ida y vuelta de latest/history/health/error, `is_stale` según `status`, conversión a UTC, historial vacío y rechazo de payloads inválidos.

---

## B2 – Documento de contrato y fixtures

**Objetivo.** Que backend y Flutter puedan implementarse **solo con este documento**, sin leer el código del otro.

**Implementación.**

- [`API_CONTRACT.md`](vix-backend/API_CONTRACT.md) cubre:
  1. Convenciones: base `/api/v1`, solo `GET`, JSON `snake_case`, campos siempre presentes (`null` si no hay valor, nunca omitidos), precios como números (en Dart `(value as num).toDouble()`), tabla de `Cache-Control` y rate limit por endpoint.
  2. Timestamps: instantes ISO-8601 UTC con `Z`; velas diarias con `date` `YYYY-MM-DD` del día de trading en `America/New_York` (sin conversión de zona en el cliente, que podría mover el día).
  3. `/vix/latest`: tabla de campos, cálculo de `change` / `change_percent`, regla de `status` por antigüedad (≤20 min `current`; ≤60 `delayed`; >60 `stale`) y comportamiento sugerido del cliente (p. ej. no disparar alertas con datos `stale`).
  4. `/vix/history`: matriz rango/intervalo, ventana que termina en el dato más reciente, tope de 2000 puntos con fusión de velas vecinas, historial vacío = `200` con `data: []`.
  5. `/health`: siempre `200` si el proceso responde; el problema aparece en `status: degraded`.
  6. Tabla de errores (código HTTP ↔ `code`).
  7. Rate limiting y cabecera `Retry-After`.
  8. Índice de fixtures.
- **Fixtures JSON** en [`tests/fixtures/api/`](vix-backend/tests/fixtures/api/): 4 de `latest` (current, delayed, stale, sin cierre previo), 6 de `history` (1d, 1w, 1m, 1y, 5y, vacío), 2 de `health` y 8 de errores (`error_<code>.json`). Los tests del backend las usan, y los de Flutter las reutilizarán.
- [`tests/test_api_contract.py`](vix-backend/tests/test_api_contract.py) mantiene el contrato honesto: cada fixture debe validar contra su esquema, las fixtures de historial deben ser coherentes (OHLC válido, sin mezclar `timestamp` y `date`), cada fixture de error debe llamarse como su `code`, y los ejemplos de OpenAPI deben validar contra su modelo.

**Desviación respecto al plan.** El plan indicaba 404/503 para la BD vacía; el contrato final define `503 data_unavailable` en `/latest` (los datos aún no existen, no el recurso) y `200` con `data: []` en `/history`.

---

# Sección C: Servidor web Python (FastAPI)

## C1 – Esqueleto de la app, `/health`, Dockerfile

**Objetivo.** Un servidor arrancable en contenedor, con manejo uniforme de errores y un endpoint de salud.

**Implementación.**

- [`app/main.py`](vix-backend/app/main.py): `create_app()` (fábrica) configura el logging según `LOG_LEVEL`, crea `FastAPI(title="VIX API", version="1")`, registra los manejadores de excepciones y el router. Se ejecuta con `uvicorn app.main:create_app --factory`. No arranca ningún planificador: el docstring recuerda que recolectar es trabajo del worker.
- [`app/api/errors.py`](vix-backend/app/api/errors.py): convierte **cualquier** fallo en el envoltorio de error.
  - `ApiError(status_code, code, message)` es la excepción que lanzan las rutas.
  - Manejadores para `ApiError`, `HTTPException` de Starlette (404 → `not_found`, 405 → `method_not_allowed`, conservando cabeceras como `Allow`), `RequestValidationError` (422 `invalid_parameter` con los nombres de los parámetros erróneos), `OperationalError` de SQLAlchemy (503 `database_unavailable`, con la traza en el log) y `Exception` (500 `internal_error`, **sin filtrar detalles al cliente**).
  - `error_response` siempre añade `Cache-Control: no-store` para que un error nunca se cachee.
- [`app/api/vix_routes.py`](vix-backend/app/api/vix_routes.py), `get_health`: lee la fila de `collector_status` (esa lectura sirve de *ping* a la BD). Si falla con `SQLAlchemyError` devuelve `status: degraded, database: error, collector: null`; si el colector está en `error`, `degraded`; si no, `ok`. Siempre `200` y `Cache-Control: no-store`.
- [`Dockerfile`](vix-backend/Dockerfile): una única imagen `python:3.13-slim` para API y worker (solo difiere el comando). Copia `requirements.txt` antes que el código para aprovechar la caché de capas, ejecuta como usuario no root (`useradd --system app`) y su `CMD` hace `alembic upgrade head && exec uvicorn ...`: migra primero y `exec` reemplaza la shell para que uvicorn reciba las señales de parada. Incluye `--proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}` (ver C4).
- [`docker-compose.yml`](vix-backend/docker-compose.yml), servicio `api`: construye la imagen, usa `env_file: .env` y **sobrescribe** `DATABASE_URL` con host `postgres` (dentro de compose el host no es `localhost`); puerto `127.0.0.1:8000`; `depends_on` con `service_healthy` sobre Postgres.

**Pruebas** ([`tests/test_health.py`](vix-backend/tests/test_health.py)): salud antes de la primera ejecución, tras un éxito, `degraded` con colector fallido, con fila de estado ausente y con BD inalcanzable; errores del framework (404/405/422) con el envoltorio; los errores inesperados no filtran detalles.

**Hecho cuando:** `curl localhost:8000/api/v1/health` responde OK desde el contenedor.

---

## C2 – `/vix/latest` con lógica de obsolescencia

**Objetivo.** Devolver el último valor con su variación y un estado (`current/delayed/stale`) que tenga en cuenta el horario del mercado, para no marcar como obsoletos los datos de un fin de semana.

**Implementación.**

- **Calendario de mercado** ([`app/market_calendar/`](vix-backend/app/market_calendar/)). Decisión abierta del plan resuelta: lista de festivos mantenida a mano **detrás de una interfaz**, para poder cambiar a `exchange_calendars` más adelante.
  - [`market_calendar.py`](vix-backend/app/market_calendar/market_calendar.py): `MarketCalendar` (Protocol) con `is_open(instant)` y `last_close(instant)`.
  - [`holiday_list_calendar.py`](vix-backend/app/market_calendar/holiday_list_calendar.py): `HolidayListCalendar`. La sesión del VIX se modela como 03:15–16:15 hora de Nueva York en días laborables que no estén en `HOLIDAYS` (festivos 2026–2028 incluidos). `last_close` devuelve el final de la última sesión terminada: si hoy aún no ha cerrado, parte de ayer, y retrocede mientras el día no sea de trading. Limitaciones documentadas en el código: hay que añadir cada año nuevo a mano y no se modelan cierres anticipados.
- **Estado** ([`app/staleness.py`](vix-backend/app/staleness.py)), `get_data_status`:
  - `reference = now` si el mercado está abierto; si está cerrado, `reference = calendar.last_close(now)`.
  - `age = reference - observed_at`; `> stale_after` → `STALE`; `> 20 min` (`DELAYED_AFTER`) → `DELAYED`; si no → `CURRENT`.
  - Así un dato del último cierre sigue `current` durante la noche y el fin de semana, pero un dato antiguo pasa a `stale` cuando reabre el mercado.
- **Ruta** `get_latest_vix` en `vix_routes.py`:
  1. `repo.get_latest`; si no hay observaciones → `ApiError(503, "data_unavailable", ...)`.
  2. `Cache-Control: public, max-age=30`.
  3. `repo.get_previous_close` y el helper `_compare_to_close`: `change = value - previous_close` (2 decimales), `change_percent = change / previous_close * 100` (calculado **antes** de redondear `change`, 2 decimales). Sin cierre previo, los tres campos son `null` a la vez.
  4. `value` = cierre de la última vela; `timestamp` = hora de la vela; `last_updated` = `fetched_at`; `status` = `get_data_status(...)` con `stale_after = STALE_AFTER_MINUTES`.
- **Inyección de dependencias para testear**: `get_current_time` y `get_market_calendar` son dependencias de FastAPI, por lo que los tests fijan "ahora" y el calendario sin parchear nada.

**Pruebas.** [`tests/test_staleness.py`](vix-backend/tests/test_staleness.py), parametrizadas: sesión abierta (según antigüedad), tras el cierre, fin de semana, festivo, dato antiguo cuando reabre el mercado y horarios según hora de Nueva York (incluido el horario de verano). [`tests/test_latest.py`](vix-backend/tests/test_latest.py): respuesta idéntica a las fixtures del contrato, uso de la observación más reciente, sin cierre previo y BD vacía (503).

---

## C3 – `/vix/history`

**Objetivo.** Servir velas para los cinco rangos de la app validando las combinaciones y limitando el tamaño de respuesta.

**Implementación.**

- [`app/history.py`](vix-backend/app/history.py):
  - `RangeRule(window, default_interval, allowed_intervals)` y la tabla `RANGE_RULES`: `1d` = 24 h (por defecto 5m; permite 1m/5m/30m/1h), `1w` = 7 días (30m; 5m/30m/1h), `1m` = 31 días, `1y` = 365 y `5y` = 1826 días (los tres solo `1d`). La propiedad `is_daily` indica que la respuesta sale de `vix_daily`.
  - `INTERVAL_DURATIONS`: de `HistoryInterval` a `timedelta` para el `date_bin`.
  - `downsample(candles, limit=2000)`: si hay más del límite, agrupa vecinas en grupos de `ceil(n / limit)` y fusiona cada grupo en una vela que **empieza donde empieza la primera**, con `high` = máx., `low` = mín. y `close` = último cierre (el `open` es el de la primera). Funciona con `Candle` y `DailyCandle` (TypeVar).
- Ruta `get_vix_history`:
  - `range` es obligatorio (un `HistoryRange` sin valor por defecto) e `interval` opcional; un valor desconocido produce 422 `invalid_parameter` por el manejador global.
  - Si el `interval` (o el por defecto) no está en `allowed_intervals` → `ApiError(422, "invalid_range_interval", ...)` con el mensaje que lista los permitidos.
  - Rangos diarios: `repo.query_daily` → `DailyPoint`; intradía: `repo.query_intraday(window, bucket)` → `IntradayPoint`. En ambos casos pasa por `downsample`.
  - `last_updated` = `fetched_at` de la vela más reciente; `null` si no hay datos (la BD vacía devuelve `200` con `data: []`).
  - `Cache-Control: public, max-age=300`.

**Pruebas** ([`tests/test_history.py`](vix-backend/tests/test_history.py)): forma y recuento esperados por cada rango/intervalo, alineación y fusión de velas, coherencia con la fixture, BD vacía, pares no permitidos y parámetros desconocidos/ausentes (422) y casos de `downsample` (listas cortas intactas, fusión, velas diarias y límite nunca superado).

---

## C4 – Rate limiting y cabeceras de caché

**Objetivo.** Proteger la API de abuso y permitir que clientes e intermediarios cacheen.

**Implementación** ([`app/api/rate_limit.py`](vix-backend/app/api/rate_limit.py)):

- `slowapi.Limiter` con `key_func=get_remote_address` y almacenamiento en memoria (suficiente para un único proceso de API).
- El límite se aplica con `@limiter.shared_limit(current_limit, scope="vix")` en `latest` y `history`: **un contador compartido por cliente** para ambos endpoints (no 60 por cada uno). `current_limit()` lee `RATE_LIMIT` en **cada petición** en lugar de congelarlo al importar el módulo, de modo que los tests pueden cambiarlo. `/health` no tiene límite.
- `handle_rate_limit_exceeded` devuelve `429 rate_limited` con el envoltorio y la cabecera `Retry-After`, calculada con las estadísticas de la ventana del limitador (`max(1, ceil(reset - now))`); si algo falla, usa el tamaño completo de la ventana, que siempre es suficiente.
- **Nota de proxy de confianza** (docstring del módulo y `Dockerfile`): detrás de un proxy inverso todas las peticiones parecerían venir del proxy y compartirían límite. uvicorn arranca con `--proxy-headers` y `--forwarded-allow-ips=<proxy>` (por defecto solo `127.0.0.1`) para leer `X-Forwarded-For` **solo de ese proxy**. Nunca debe usarse `*` si el puerto es accesible directamente, porque un cliente podría elegir su propia IP enviando la cabecera.
- Cabeceras de caché: `public, max-age=30` en latest, `public, max-age=300` en history, `no-store` en health y en cualquier error.

**Pruebas** ([`tests/test_rate_limit_and_caching.py`](vix-backend/tests/test_rate_limit_and_caching.py)): superar el límite devuelve 429 con envoltorio; el límite se comparte entre latest y history; `X-Forwarded-For` no permite esquivarlo; `/health` no se limita; valores de `Cache-Control` y que los errores nunca son cacheables. La fixture autouse `reset_rate_limiter` de `conftest.py` reinicia los contadores entre tests.

---

## C5 – Proveedor Yahoo y validadores

**Objetivo.** Obtener velas de Yahoo Finance de forma robusta: tolerar nulos, respuestas vacías y errores, y **no dejar entrar nunca un dato absurdo** a la base de datos.

**Implementación.**

- [`app/providers/base.py`](vix-backend/app/providers/base.py): `MarketDataProvider` (Protocol) con `name`, `fetch_intraday(range_text, interval)` y `fetch_daily(range_text)`. Cualquier proveedor que cumpla la interfaz sirve; los tests usan dobles.
- [`app/providers/provider_error.py`](vix-backend/app/providers/provider_error.py): `ProviderError` con atributo `retryable`.
- [`app/providers/yahoo.py`](vix-backend/app/providers/yahoo.py), `YahooProvider`:
  - Cliente `httpx` con timeout de 10 s y `User-Agent` descriptivo (`vix-indicator-backend/0.1 (personal project)`), sin suplantar navegadores. Acepta un `client` inyectado para los tests.
  - `_fetch_result` llama a `/v8/finance/chart/^VIX`. Clasificación de fallos: error de red/timeout, `429` y `5xx` → `ProviderError(retryable=True)`; otros `4xx` → no reintentable; `404` o resultado vacío ("Not Found") → "sin datos" (`None`, lista vacía); cuerpo que no es un documento `chart` o un error de Yahoo distinto de "Not Found" → `ProviderError` no reintentable.
  - `_rows` itera las filas y **salta toda fila con algún nulo o valor no finito** (Yahoo devuelve `null` para velas que aún no se han formado) y falla con `ProviderError` si la forma del resultado es inesperada.
  - `_to_price` convierte a `Decimal(str(round(v, 3)))`, coherente con `Numeric(8, 3)` y sin errores binarios.
  - `fetch_intraday`: epoch → `datetime` UTC, orden ascendente, validación. `fetch_daily`: la fecha se calcula con la zona horaria que informa Yahoo (`exchangeTimezoneName`) para obtener el día de trading correcto.
- [`app/providers/validators.py`](vix-backend/app/providers/validators.py): una vela es válida si todos sus valores son finitos, están **estrictamente entre 5 y 200**, cumple `low <= open/close <= high`, y no es futura (`time_stamp <= now`, con zona horaria obligatoria; para diarias, `date <= today`). `keep_valid_candles` y `keep_valid_daily_candles` filtran y registran con `warning` cuántas se descartaron.
- **Fixtures de Yahoo** en [`tests/fixtures/yahoo/`](vix-backend/tests/fixtures/yahoo/): respuesta intradía, diaria, intradía con nulos, resultado vacío y error `Not Found`.

**Pruebas.** [`tests/test_yahoo_provider.py`](vix-backend/tests/test_yahoo_provider.py), sin red (con `httpx.MockTransport`): parseo de fixtures, omisión de nulos, fecha diaria en zona del exchange, respuestas vacías, 429/5xx reintentables, 4xx no reintentable, fallo de red reintentable, cuerpos malformados, error inesperado y descarte de velas inválidas. [`tests/test_validators.py`](vix-backend/tests/test_validators.py): vela válida, plana, casos inválidos parametrizados, límites justo dentro, futuro y *naive*.

---

## C6 – Colector `run_once`

**Objetivo.** Ejecutar un ciclo de recolección que sea seguro ante concurrencia y fallos: nunca más de un conjunto de peticiones a Yahoo por ciclo y nunca dejar datos corruptos.

**Implementación** ([`app/collector/collection_cycle.py`](vix-backend/app/collector/collection_cycle.py), con [`FetchedData`](vix-backend/app/collector/fetched_data.py) y [`RunResult`](vix-backend/app/collector/run_result.py) en archivos propios; `RunResult` = `OK | ERROR | SKIPPED`):

1. **Bloqueo asesor.** `run_once` abre una conexión dedicada en `AUTOCOMMIT` y ejecuta `pg_try_advisory_lock(7204001)`. Si otro proceso/ciclo lo tiene devuelve `SKIPPED` sin tocar al proveedor. El bloqueo pertenece a la **conexión**, por eso esta se mantiene abierta durante toda la ejecución; se libera en `finally` con `pg_advisory_unlock`, y si eso falla se invalida la conexión (cerrarla también libera el lock, y así no vuelve contaminada al pool).
2. **Estado `running`.** En una sesión propia se marca `running` y se hace commit (visible inmediatamente en `/health`).
3. **Descarga con reintentos** (`_fetch_with_retries`): pide intradía `1d`/`5m` y diario `5d` (cubre la vela de hoy y los días anteriores, para finalizar un cierre perdido). Ante `ProviderError` **reintentable** reintenta hasta `MAX_RETRIES = 3` veces con backoff exponencial **con jitter**: `2 s × 2^intento × (1 + jitter())`. Un error no reintentable, o agotar reintentos, se propaga. `sleep` y `jitter` son parámetros inyectables, así los tests no esperan de verdad.
4. **Escritura atómica.** En otra sesión: `upsert_observations`, `upsert_daily` y `update_collector_status("ok")` en **una sola transacción**: velas y estado cambian juntos o no cambian.
5. **Fallo.** Cualquier excepción se registra, `_record_failure` guarda `error` (texto `Tipo: mensaje` truncado a 500 caracteres) y se devuelve `ERROR`. Como la escritura de velas está en una transacción que no llegó a commit, **no se escribe nada parcial** y la API sigue sirviendo el último dato válido. Si ni siquiera se puede registrar el fallo (BD caída) se loguea y el siguiente ciclo lo reintenta. `run_once` nunca lanza excepciones por fallos de proveedor o BD.

**Pruebas** ([`tests/test_collector.py`](vix-backend/tests/test_collector.py), con un `FakeProvider` configurable): éxito y estado `ok`; idempotencia al repetir; backoff exponencial y efecto del jitter; fallo tras reintentos con datos intactos y estado `error`; error no reintentable sin reintentos; fallos consecutivos acumulados y reseteados; fallo de escritura en BD sin guardar nada; segunda ejecución `SKIPPED` mientras se mantiene el lock; lock liberado tras cada ejecución; ejecuciones concurrentes llaman al proveedor una sola vez.

---

## C7 – Worker, seed y retención

**Objetivo.** Convertir `run_once` en un servicio permanente y poblar la base de datos inicial.

**Implementación.**

- [`app/worker.py`](vix-backend/app/worker.py) (`python -m app.worker`):
  - `BlockingScheduler` de APScheduler con dos trabajos, ambos `max_instances=1` y `coalesce=True` (un ciclo lento no se solapa consigo mismo y las ejecuciones perdidas se funden en una en vez de acumularse):
    - `collect` (`interval`, cada `COLLECT_INTERVAL_MINUTES`): `next_run_time=now`, así que el primer ciclo ocurre al arrancar. Llama a `run_once(get_engine(), provider)`.
    - `retention` (`CronTrigger` 03:15 hora de Nueva York): abre sesión, `repo.delete_intraday_older_than`, commit y loguea cuántas observaciones se eliminaron.
  - `main()` configura logging y arranca con `YahooProvider(settings.yahoo_base_url)`.
  - `build_scheduler` está separado de `main` para poder comprobar la configuración en un test sin arrancar el bucle.
- [`app/seed.py`](vix-backend/app/seed.py) (`docker compose run --rm api python -m app.seed`): carga única de **5 años de velas diarias** (`range=5y&interval=1d`) y **~30 días de velas de 5 min** (`range=1mo&interval=5m`) en una sola transacción. Es seguro repetirlo porque usa upserts. Hace dos llamadas a Yahoo (una por serie); el plan hablaba de una "llamada" para el diario más el intradía.
- [`docker-compose.yml`](vix-backend/docker-compose.yml), servicio `worker`: misma imagen, `command: ["python", "-m", "app.worker"]`, `restart: unless-stopped`, y `depends_on: api: condition: service_healthy`. Como el contenedor `api` es quien ejecuta las migraciones, esperar a que esté sano garantiza que las tablas existen.
- Commit `9e2e8bc` ("Fix api healthcheck path"): el healthcheck del contenedor `api` apunta a `/api/v1/health`. Se usa `python -c urllib.request.urlopen(...)`, porque la imagen slim no incluye `curl`.

**Prueba** ([`tests/test_worker.py`](vix-backend/tests/test_worker.py)): ambos trabajos tienen `max_instances == 1` y `coalesce` activado.

**Observación.** El trabajo de retención se programa a las 03:15 de Nueva York, que es exactamente la hora (`SESSION_OPEN`) en la que `HolidayListCalendar` considera que abre la sesión del VIX. El comentario del código ("las noches son tranquilas") sigue siendo razonable porque a esa hora el volumen es mínimo y la operación es corta, pero conviene tenerlo presente si se mueve la ventana de sesión.

**Hecho cuando:** `docker compose up` muestra una llamada al proveedor por ciclo en los logs y el seed puebla ambas tablas.

---

## C8 – Pruebas de aceptación del backend

**Objetivo.** Demostrar de extremo a extremo (puntos 1–3 de la sección 11 de `migrationPlan.md`) las dos propiedades que motivan toda la arquitectura.

**Implementación** ([`tests/test_acceptance.py`](vix-backend/tests/test_acceptance.py)). Usan datos y sesiones **reales** (commit real, sin mockear el repositorio) y ninguna toca la red. La fixture `clean_tables` vacía tablas y reinicia `collector_status` antes y después de cada test; `make_client` crea una app por test cuyas peticiones reciben cada una su propia sesión sobre datos confirmados y un "ahora" fijo.

1. **`test_parallel_api_clients_cause_exactly_one_provider_request_set`**. Un `CountingProvider` cuenta las peticiones y **retiene** la primera descarga con un `threading.Event` hasta que el test la libera. Mientras el ciclo está en vuelo:
   - 20 clientes paralelos (`ThreadPoolExecutor`) leen `/vix/latest`: todos reciben `200`.
   - Un segundo `run_once` simultáneo (como si hubiera otro worker) devuelve `SKIPPED`.
   - Al liberar al proveedor, el primero termina en `OK` y el contador total es **exactamente 2** (una petición intradía y una diaria: un solo ciclo).
   Esto demuestra que la lectura de la API no genera tráfico al proveedor y que el lock evita ciclos solapados.
2. **`test_unreachable_provider_keeps_serving_the_last_value_as_stale`**. Un `YahooProvider` real apuntando a `http://127.0.0.1:1` (nadie escucha) provoca fallos de conexión reintentables. El resultado es `ERROR`; el número de filas en `vix_observations` y `vix_daily` no cambia; no hay ninguna vela con `close` nulo; `collector_status` queda en `error` con `consecutive_failures == 1`. Después, con el reloj adelantado (`LATER`, aún dentro de sesión), `/vix/latest` devuelve el último valor (`17.42`, mismo `timestamp`) con `is_stale == true` y `status == "stale"`.

**Hecho cuando:** `pytest` completo en verde y verificados los puntos 1–3 de la sección 11.

---

## Resumen de la suite de pruebas

| Archivo | Cubre |
| --- | --- |
| `test_repo.py` | Upserts, consultas, buckets, retención, estado (A4) |
| `test_schemas.py`, `test_api_contract.py` | Esquemas, fixtures y OpenAPI (B1, B2) |
| `test_health.py` | `/health` y manejo de errores (C1) |
| `test_staleness.py`, `test_latest.py` | Calendario, estado y `/vix/latest` (C2) |
| `test_history.py` | `/vix/history` y `downsample` (C3) |
| `test_rate_limit_and_caching.py` | 429 y `Cache-Control` (C4) |
| `test_yahoo_provider.py`, `test_validators.py` | Proveedor y validación (C5) |
| `test_collector.py` | Lock, reintentos, atomicidad (C6) |
| `test_worker.py` | Configuración del planificador (C7) |
| `test_acceptance.py` | Concurrencia y fallo del proveedor (C8) |

Los tests que tocan base de datos necesitan Postgres en marcha (`docker compose up -d postgres`) y trabajan sobre la base `<db>_test`, nunca sobre los datos de desarrollo. Ningún test llama a Yahoo.

## Cómo ejecutarlo

```bash
cd vix-backend
cp .env.example .env            # ajustar POSTGRES_PASSWORD y DATABASE_URL
docker compose up -d postgres   # solo la base de datos
pytest                          # suite completa
docker compose up -d --build    # postgres + api (migra al arrancar) + worker
docker compose run --rm api python -m app.seed   # carga inicial (una vez)
curl http://localhost:8000/api/v1/health
```

## Decisiones y desviaciones respecto al plan

| Tema | Plan | Implementado | Motivo |
| --- | --- | --- | --- |
| Estructura de módulos | `models.py`, `schemas.py`, `collector.py` | Paquetes con una clase por archivo | Regla de `CLAUDE.md` |
| Nombre de columna | `ts` | `time_stamp` (migración `0002`) | Regla de nombres descriptivos |
| BD vacía en `/latest` | 404/503 | `503 data_unavailable` | Los datos aún no existen |
| BD vacía en `/history` | No especificado | `200` con `data: []` | Un gráfico vacío no es un error |
| Calendario de mercado | Decisión abierta | Lista de festivos a mano tras la interfaz `MarketCalendar` | Simplicidad, sustituible después |
| Seed | Una llamada de 5 años + ~30 días 5m | Dos llamadas (`5y` diario y `1mo` 5m) | Son series distintas de Yahoo |
| Rate limit | 60/min/IP | Contador compartido entre `latest` y `history` | Límite real por cliente |

## Pendiente

- **Sección D** (Flutter): config, `VixService`, `VixHistoryService`, pantalla principal, servicio en segundo plano y tests.
- **Sección E** (despliegue en el PC): endurecer compose, red para el móvil, copias de seguridad y verificación final (puntos 4–6 de la sección 11).
- Mantener `HOLIDAYS` al día antes de cada año nuevo (la lista actual llega hasta 2028).
