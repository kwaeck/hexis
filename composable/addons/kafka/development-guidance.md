# Apache Kafka — Development Guidance

Cross-cutting engineering guidance for producing and consuming events with Apache Kafka or Kafka-compatible brokers (e.g., Redpanda).

---

## 1. Topic Design, Partitioning & Ordering

* **`[Mandatory]`** Choose partition keys deliberately: Kafka guarantees ordering **only within a single partition**. Always key events by the entity/aggregate ID whose causal order matters (e.g., `account_id`, `order_id`), and avoid hot-key skew (a single key receiving disproportionate traffic).
* **`[Recommended]`** Keep messages focused and bounded (typically kilobytes, not megabytes). For large binary payloads, store the blob in object storage and publish a reference event (claim-check pattern).
* **`[Recommended]`** Use explicit, versioned, backward-compatible schemas (Protobuf, Avro, or strict JSON Schema + Schema Registry) rather than ad-hoc untyped JSON dictionaries that silently break downstream consumers.

---

## 2. Delivery Semantics, Idempotency & Offset Commits

* **`[Mandatory]`** Design every consumer for **at-least-once** delivery and **idempotent processing** (deduplication by `event_id` / idempotency key or natural upsert/unique constraint). Rebalances, crashes, and retries will redeliver messages.
* **`[Mandatory]`** Disable `enable.auto.commit` for consumers whose side effects must not be lost: commit offsets **only after** processing and persisting the result (or batch). Auto-committing before processing silently drops messages on crashes.
* **`[Recommended]`** Enable `enable.idempotence = true` and `acks = "all"` on producers for critical event streams so transient broker retries do not create duplicate or lost writes.

---

## 3. Error Handling, Poison Pills & Rebalance Safety

* **`[Mandatory]`** Distinguish **transient failures** (DB timeout, upstream 503 → bounded backoff retry) from **poison-pill / permanent failures** (deserialization error, invalid schema → route to a Dead-Letter Topic with original headers, error reason, and offset metadata so one bad message never blocks an entire partition indefinitely).
* **`[Mandatory]`** Never block the consumer poll loop longer than `max.poll.interval.ms` — doing so triggers continuous consumer-group rebalance storms. Keep per-message/batch processing bounded or pause partitions while offloading heavy work.
* **`[Recommended]`** Handle `SIGINT`/`SIGTERM` gracefully by stopping consumption, finishing in-flight processing, committing final offsets, flushing producer buffers (`flush()`), and leaving the consumer group cleanly.

---

## 4. Observability & Testing

* **`[Recommended]`** Monitor consumer lag per topic/partition, DLQ message rate, rebalance frequency, and producer error/latency metrics. Propagate trace/correlation IDs in Kafka message headers.
* **`[Recommended]`** Test serialization compatibility and idempotent handler logic with fast unit tests, and verify end-to-end produce/consume/DLQ flows against an ephemeral local broker (e.g., Redpanda or Kafka testcontainer) in integration tests.
