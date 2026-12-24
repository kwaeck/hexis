# Kafka Add-On — Artifacts

## Event Envelope & Idempotent Consumer Checklist

* **Headers**: `event_id` (UUIDv7/UUIDv4), `event_type`, `schema_version`, `traceparent` (correlation).
* **Partition key**: Aggregate/entity ID requiring causal ordering.
* **Producer defaults**: `acks=all`, `enable.idempotence=true`, `compression.type=lz4` or `zstd`, explicit `flush()` on shutdown.
* **Consumer defaults**: `enable.auto.commit=false`, idempotent persistence check on `event_id` or natural key, bounded retries for transient errors, Dead-Letter Topic (`<topic>.dlq`) for permanent deserialization/validation failures.
