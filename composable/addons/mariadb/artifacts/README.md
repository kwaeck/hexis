# MariaDB Add-On — Artifacts

## Table, Index & Pool Checklist

* **Engine & charset**: `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci`.
* **SQL mode**: Strict (`STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION`).
* **Keys & types**: Explicit monotonic primary key (`BIGINT UNSIGNED AUTO_INCREMENT` or UUIDv7), `DATETIME(6)` in UTC for timestamps, `DECIMAL(p, s)` for money.
* **Pool settings**: Bounded `max_connections`, `acquire_timeout`, `idle_timeout`, and connection health check (`pool_pre_ping` / `CONN_HEALTH_CHECKS`).
* **Migrations**: Versioned SQL / Alembic / Django migrations; verify `ALGORITHM=INSTANT` or `INPLACE` on large tables.
