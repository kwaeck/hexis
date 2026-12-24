# ClickHouse — Hexis Add-On Bundle

* **Bundle ID**: `clickhouse`
* **Layer**: `addons/`
* **Version**: `1.0.0`
* **Scope**: Columnar OLAP schema modeling (`MergeTree` family), `ORDER BY` / `PARTITION BY` key design, batched ingestion (never single-row inserts), query performance, materialized views, and Rust/Python client patterns for **ClickHouse**.
* **Composition**: Composes with any language or framework bundle (`rust`, `python`, `fastapi`, `django`, etc.) on top of [engineering-foundations](../../foundations/engineering-foundations/README.md).

## Contents

* [development-guidance.md](development-guidance.md): Columnar OLAP modeling, batch ingestion, avoiding mutations, and query discipline.
* [solution-catalogue.yml](solution-catalogue.yml): ClickHouse patterns and clients (Rust `clickhouse` crate, Python `clickhouse-connect`).
* [artifacts/README.md](artifacts/README.md): `MergeTree` schema & ingestion checklist.
