# ClickHouse Add-On — Artifacts

## `MergeTree` Schema & Ingestion Checklist

* **Engine**: `MergeTree` (or `ReplicatedMergeTree` in HA clusters); `ReplacingMergeTree(updated_at)` only when idempotent upserts are required.
* **`PARTITION BY`**: Coarse time bucket (`toYYYYMM(occurred_at)`), never high-cardinality IDs.
* **`ORDER BY`**: Low-cardinality filter columns first, timestamp last (`(tenant_id, event_type, occurred_at)`).
* **Types**: `LowCardinality(String)` for repeated enums/tags, `DateTime64(3, 'UTC')`, avoid unnecessary `Nullable(...)`.
* **Ingestion**: Batched inserts (1k–100k rows or periodic flush) or `async_insert=1`; zero `ALTER UPDATE`/`DELETE` in hot paths.
* **Verification**: Inspect `EXPLAIN indexes = 1` on primary analytical queries to confirm primary-key granule pruning.
