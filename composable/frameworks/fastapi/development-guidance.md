# Python FastAPI — Development Guidance

Python and FastAPI-specific engineering practices designed to compose with `engineering-foundations`. Uses the same four normativity levels: `[Mandatory]`, `[Recommended]`, `[Investigate]`, and `[Context-dependent]`.

---

## 1. Environment, Packaging & Project Layout

* **`[Mandatory]`** Use `pyproject.toml` with a locked virtual environment (`uv` + `uv.lock` preferred; Poetry/Hatch acceptable when already standardized). Never install dependencies into system Python or rely on unpinned `requirements.txt` for applications.
* **`[Recommended]`** Organize non-trivial services by domain/feature package rather than giant flat `routers.py` / `schemas.py` / `models.py` monoliths:
  ```text
  src/<app>/
  ├── main.py          # FastAPI app factory, lifespan, middleware, exception handlers
  ├── config.py        # pydantic-settings typed configuration
  ├── db.py            # engine, session factory, transaction helpers
  └── <domain>/
      ├── router.py    # HTTP transport only (status codes, Depends, DTO mapping)
      ├── schemas.py   # Pydantic v2 request/response models
      ├── service.py   # Domain logic & use cases (framework-independent)
      └── models.py    # Persistence / ORM models
  ```
* **`[Context-dependent]`** Small single-purpose microservices (3–5 endpoints) can stay flat (`main.py`, `schemas.py`, `service.py`) until domain boundaries justify sub-packages.

---

## 2. Async vs Sync Endpoints & Event-Loop Hygiene

* **`[Mandatory]`** Never run blocking I/O (synchronous `requests`, blocking `psycopg2`/`sqlite3`, heavy disk reads, `time.sleep`, or CPU-bound loops) inside an `async def` FastAPI endpoint or dependency. Doing so stalls the entire Uvicorn `asyncio` event loop for every concurrent request.
* **`[Recommended]`** Follow FastAPI's concurrency rule strictly:
  * Use `async def` **only** when the endpoint awaits genuinely async I/O (`httpx.AsyncClient`, async SQLAlchemy + `asyncpg`/`aiosqlite`, `redis.asyncio`).
  * Use plain `def` when calling synchronous libraries — FastAPI automatically dispatches `def` endpoints to AnyIO's worker threadpool.
  * For CPU-bound work inside an async path, offload to a process pool (`ProcessPoolExecutor`) or background worker queue rather than the event loop.
* **`[Recommended]`** Manage shared clients, DB engines, and connection pools in FastAPI's `lifespan` async context manager (`@asynccontextmanager async def lifespan(app: FastAPI)`) instead of deprecated `@app.on_event("startup")` / `"shutdown"` hooks or import-time globals.

---

## 3. Pydantic v2 Contracts & OpenAPI Discipline

* **`[Mandatory]`** Use Pydantic v2 (`model_validate`, `model_dump`, `ConfigDict`, `Annotated`) and define explicit request and response models (`response_model=...` or return type annotation). Never return raw ORM model instances directly without a response schema — doing so risks accidental data leakage (password hashes, internal flags) and lazy-load crashes.
* **`[Recommended]`** Separate input DTOs (`CreateXRequest`, `UpdateXRequest`), response DTOs (`XResponse`), and ORM/database models. Sharing one class across HTTP input, DB persistence, and HTTP output couples external API contracts to internal table columns.
* **`[Recommended]`** Use `Annotated[T, Query(...)]`, `Annotated[T, Depends(...)]`, and `Field(...)` constraints so validation rules, defaults, and OpenAPI docs stay in sync as a single source of truth.
* **`[Investigate]`** Endpoints returning untyped `dict[str, Any]` or relying on `response_model=None` outside streaming/binary downloads.

---

## 4. Dependency Injection & Separation of Responsibilities

* **`[Recommended]`** Keep routers thin: parse/validate HTTP inputs, resolve dependencies (`Depends`), delegate business logic to a service function/class, and translate domain errors into HTTP responses.
* **`[Recommended]`** Use generator/async-generator dependencies (`yield session`) for per-request resources (DB sessions, unit-of-work transactions) so cleanup runs deterministically even on exceptions.
* **`[Investigate]`** Deeply nested chains of `Depends(...)` that obscure execution order or perform hidden write side effects. Keep dependencies focused on auth, configuration, resource acquisition, and query parameters.

---

## 5. Persistence & Migrations

* **`[Recommended]`** Use SQLAlchemy 2.0 typed style (`Mapped[...]`, `mapped_column(...)`, `select(...)`) with Alembic migrations for relational databases.
* **`[Mandatory]`** Disable implicit lazy loading in async SQLAlchemy (`lazy="raise"` or explicit `selectinload` / `joinedload`) — implicit lazy loads fail with `MissingGreenlet` in async sessions and cause N+1 queries in sync sessions.
* **`[Mandatory]`** Never modify production schemas with `Base.metadata.create_all()`; always ship versioned, reviewed Alembic migrations.
* **`[Recommended]`** Keep transaction boundaries explicit at the use-case/service boundary (`async with session.begin():` or explicit commit/rollback per unit of work).

---

## 6. Error Handling & Observability

* **`[Recommended]`** Raise typed domain exceptions from services and register centralized FastAPI exception handlers (`app.add_exception_handler`) that map them to consistent RFC 9457 (`application/problem+json`) or uniform JSON error payloads.
* **`[Mandatory]`** Never expose raw stack traces, SQL errors, or internal file paths in production HTTP responses.
* **`[Recommended]`** Use structured logging (`structlog` or JSON-formatted `logging`) with request correlation IDs propagated via `contextvars` middleware, and expose lightweight `/healthz` (liveness) and `/readyz` (readiness) endpoints.

---

## 7. Security & Configuration

* **`[Mandatory]`** Load all configuration and secrets via `pydantic-settings` (`BaseSettings`) with `SecretStr` for credentials; fail fast at startup if required configuration is missing.
* **`[Mandatory]`** Configure CORS (`CORSMiddleware`) explicitly — never combine `allow_origins=["*"]` with `allow_credentials=True`.
* **`[Mandatory]`** Enforce authentication and authorization via explicit dependencies on routers/endpoints (deny-by-default on protected routers), validate JWT signatures/audience/expiry strictly, and enforce request body size limits and rate limiting at the edge or middleware layer.

---

## 8. Background Tasks vs Distributed Queues

* **`[Context-dependent]`** Use FastAPI's `BackgroundTasks` only for short, best-effort, non-critical post-response work (e.g., sending an audit ping or fire-and-forget notification) that can tolerate being lost if the worker restarts.
* **`[Recommended]`** Use a durable task queue (Celery, Dramatiq, ARQ, or Taskiq backed by Redis/RabbitMQ/Postgres) for long-running, retryable, or business-critical jobs (emails, billing, report generation, external webhooks).

---

## 9. Typing, Linting, Formatting & Testing

* **`[Mandatory]`** Run `ruff format`, `ruff check`, and static type checking (`mypy` or `pyright`) cleanly in CI.
* **`[Recommended]`** Test FastAPI endpoints with `pytest` + `httpx.AsyncClient(transport=ASGITransport(app=app), ...)` (or `TestClient` for sync apps), overriding external dependencies via `app.dependency_overrides` rather than monkeypatching deep internals.
* **`[Recommended]`** Run database integration tests against a real isolated database (transactional rollback or ephemeral SQLite/Postgres container) so SQL constraints, migrations, and serialization are genuinely verified.
