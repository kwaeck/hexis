# Python Django — Hexis Bundle

* **Bundle ID**: `django`
* **Layer**: `frameworks/`
* **Version**: `1.0.0`
* **Category**: Full-Stack / Backend Framework Bundle
* **Scope**: Idiomatic Django application engineering covering app organization, 12-factor settings, ORM query hygiene and safe migrations, service/selector boundaries, server-rendered/HTMX and REST/typed API patterns, Django security & Admin discipline, background jobs, and `pytest-django` testing.
* **Composition**: Composes on top of [engineering-foundations](../../foundations/engineering-foundations/README.md) and [python](../../languages/python/README.md). Pairs cleanly with [vue3](../vue3/README.md), [react](../react/README.md), or [web-ui](../../languages/web-ui/README.md), plus add-ons under `../../addons/`.

## Contents

* [development-guidance.md](development-guidance.md): Django engineering practices using explicit normativity levels (`[Mandatory]`, `[Recommended]`, `[Investigate]`, `[Context-dependent]`).
* [solution-catalogue.yml](solution-catalogue.yml): Curated problem-oriented Django ecosystem catalogue with alternatives and trade-offs.
* [artifacts/README.md](artifacts/README.md): Reference patterns:
  * [app-service-and-migration-pattern.md](artifacts/app-service-and-migration-pattern.md) — Service/selector boundary, atomic transactions, N+1-free QuerySets, and safe expand-and-contract migrations.
