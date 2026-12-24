# ClickHouse — Development Guidance

Cross-cutting engineering guidance for analytical and high-throughput event workloads using ClickHouse.

---

## 1. OLAP vs OLTP Fit & Table Engine Selection

* **`[Mandatory]`** Use ClickHouse for append-heavy analytical, telemetry, log, and time-series workloads — **not** as a transactional OLTP store requiring frequent single-row `UPDATE`/`DELETE` mutations or ACID cross-table transactions.
* **`[Recommended]`** Default to `MergeTree` (or `ReplicatedMergeTree` in clustered deployments). Use `ReplacingMergeTree(version_col)` only when idempotent deduplication is needed, and remember deduplication happens asynchronously during background merges (handle deduplication in queries via `FINAL` selectively or `argMax` aggregations).

---

## 2. Primary Key (`ORDER BY`), Partitioning & Data Types

* **`[Mandatory]`** Design `ORDER BY (...)` around your dominant `WHERE` / `GROUP BY` access patterns, placing **lower-cardinality filter columns first** (e.g., `(tenant_id, event_type, toStartOfHour(timestamp), timestamp)`). The `ORDER BY` key is the single biggest lever for ClickHouse query speed and compression.
* **`[Mandatory]`** Keep `PARTITION BY` coarse (typically monthly `toYYYYMM(ts)` or daily for very high-volume tables). Over-partitioning (e.g., by `user_id` or minute) creates thousands of small parts and triggers `Too many parts` failures.
* **`[Recommended]`** Use tight column types: `LowCardinality(String)` for repeated categorical strings (< ~10k distinct values), `DateTime64(3, 'UTC')`, `Decimal` for monetary figures, and avoid `Nullable(...)` unless SQL NULL genuinely carries distinct semantics (it adds a separate null-mask column and hurts performance).

---

## 3. Batched Ingestion & Mutation Avoidance

* **`[Mandatory]`** Never issue high-frequency single-row synchronous `INSERT` statements. Batch inserts (typically 1,000–100,000 rows or buffered every 1–5 seconds) or enable ClickHouse `async_insert = 1` with `wait_for_async_insert = 1` when many concurrent writers emit small payloads.
* **`[Mandatory]`** Avoid `ALTER TABLE ... UPDATE` and `ALTER TABLE ... DELETE` in normal application paths — ClickHouse mutations rewrite entire data parts asynchronously and are expensive. Model state changes as append-only events or versioned rows.
* **`[Mandatory]`** Always use parameterized queries (`{param:Type}`) for all untrusted filter values; never interpolate user input into ClickHouse SQL strings.

---

## 4. Query Performance, Materialized Views & Migrations

* **`[Recommended]`** Never `SELECT *` on wide analytical tables; project only needed columns (columnar storage skips unread columns entirely).
* **`[Recommended]`** Use incremental **Materialized Views** (`AggregatingMergeTree` / `SummingMergeTree`) to pre-aggregate recurring dashboard queries rather than scanning raw billions of rows on every page load.
* **`[Recommended]`** Version all DDL (`CREATE TABLE`, `ALTER TABLE`, `TTL`) in explicit SQL migration files and configure `TTL` policies early for high-volume retention-bounded tables.
