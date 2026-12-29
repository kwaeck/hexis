# Hexis Software & Solution Library

This directory holds individual, opt-in software and library recommendations organized by technology subpath (`library/<group>/<slug>.yml`). Keeping library choices separate from `composable/` allows teams to adopt best practices without implicitly endorsing specific packages or services.

## Layout

```text
library/
├── common/                    # Cross-cutting services (oidc-auth, postgres, otel-logging, redis-cache)
├── engineering-foundations/   # Technology-independent practices (ADRs, secret hygiene, testing)
├── ui-foundations/            # UI architecture patterns
├── rust/                      # Rust crates (thiserror, anyhow, serde, tokio, reqwest, ...)
├── python/                    # Python packages (uv, ruff, pydantic, httpx, structlog, ...)
├── fastapi/                   # FastAPI ecosystem packages
├── django/                    # Django ecosystem packages
├── web-ui/                    # Node/TypeScript web UI packages
├── vue3/                      # Vue 3 ecosystem patterns
├── react/                     # React ecosystem packages
├── gpui/                      # GPUI ecosystem crates
├── egui/                      # egui ecosystem crates
├── vault/                     # HashiCorp Vault clients & injection patterns
├── kafka/                     # Kafka / Redpanda clients & schemas
├── clickhouse/                # ClickHouse clients & migrations
└── mariadb/                   # MariaDB drivers & tooling
```

## Selecting, Overriding, and Adding Internal Solutions

In a project's `.hexis.json`, select entries with exact IDs, group wildcards (`*`), and exclusions (`!`):

```json
{
  "version": "0.4.0",
  "profiles": ["general", "rust"],
  "library": [
    "rust/*",
    "!rust/embedded-relational-persistence",
    "common/postgres",
    "local/*"
  ]
}
```

- **Override an upstream entry**: Place a file at the exact same relative path under `.hexis/library/` (for example, `.hexis/library/rust/http-client-networking.yml`).
- **Add internal/custom solutions**: Place files under `.hexis/library/local/*.yml` (or any custom subpath) and select them with `"local/*"` or `"local/<slug>"`.
