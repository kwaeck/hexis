# Python FastAPI — Hexis Bundle

* **Bundle ID**: `fastapi`
* **Layer**: `frameworks/`
* **Version**: `1.0.0`
* **Category**: Backend Framework Bundle
* **Scope**: FastAPI HTTP API development with **Pydantic v2**, **SQLAlchemy 2.0 / Alembic**, `lifespan` management, async/sync concurrency rules, and `httpx.AsyncClient` testing.
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md) and [python](../../languages/python/README.md). Pairs cleanly with add-ons under `../../addons/` (`vault`, `kafka`, `clickhouse`, `mariadb`).

## Contents

* [development-guidance.md](development-guidance.md): FastAPI engineering practices using explicit normativity levels (`[Mandatory]`, `[Recommended]`, `[Investigate]`, `[Context-dependent]`).
* [solution-catalogue.yml](solution-catalogue.yml): Curated problem-oriented Python/FastAPI ecosystem catalogue with trade-offs and alternatives.
* [artifacts/README.md](artifacts/README.md): Reference implementations:
  * [service-and-router-pattern.md](artifacts/service-and-router-pattern.md) — Clean router → service → repository separation, `lifespan` resource lifecycle, Pydantic v2 DTOs, and `httpx.AsyncClient` integration testing.
