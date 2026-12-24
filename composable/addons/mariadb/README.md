# MariaDB — Hexis Add-On Bundle

* **Bundle ID**: `mariadb`
* **Layer**: `addons/`
* **Version**: `1.0.0`
* **Scope**: Relational OLTP engineering with **MariaDB** (InnoDB), covering `utf8mb4` charset/collation defaults, transaction & locking hygiene, connection pooling, index design, safe zero-downtime migrations, and Rust/Python client trade-offs.
* **Composition**: Composes with any language or framework bundle (`rust`, `python`, `fastapi`, `django`, etc.) on top of [engineering-foundations](../../foundations/engineering-foundations/README.md).

## Contents

* [development-guidance.md](development-guidance.md): InnoDB, `utf8mb4`, transaction isolation, pooling, indexing, and migration safety.
* [solution-catalogue.yml](solution-catalogue.yml): MariaDB patterns and ecosystem clients (Rust `sqlx`, Python `mysqlclient`/`PyMySQL`/`asyncmy`).
* [artifacts/README.md](artifacts/README.md): MariaDB table, index & connection-pool checklist.
