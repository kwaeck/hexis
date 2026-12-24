# Apache Kafka — Hexis Add-On Bundle

* **Bundle ID**: `kafka`
* **Layer**: `addons/`
* **Version**: `1.0.0`
* **Scope**: Event streaming, topic/partition design, at-least-once delivery & idempotency, consumer-group offset management, schema evolution, and dead-letter handling with **Apache Kafka** (or Kafka-compatible brokers such as Redpanda).
* **Composition**: Composes with any language or framework bundle (`rust`, `python`, `fastapi`, `django`, etc.) on top of [engineering-foundations](../../foundations/engineering-foundations/README.md).

## Contents

* [development-guidance.md](development-guidance.md): Partitioning, delivery semantics, idempotency, DLQs, schema compatibility, and observability.
* [solution-catalogue.yml](solution-catalogue.yml): Kafka operational patterns and ecosystem clients (Rust `rdkafka`/`rskafka`, Python `confluent-kafka`/`aiokafka`).
* [artifacts/README.md](artifacts/README.md): Event envelope & idempotent consumer checklist.
