# MariaDB — Development Guidance

Cross-cutting engineering guidance for relational OLTP workloads backed by MariaDB.

---

## 1. Engine, Charset & SQL Mode Defaults

* **`[Mandatory]`** Use **InnoDB** as the storage engine and **`utf8mb4`** (`utf8mb4_uca1400_ai_ci` or `utf8mb4_unicode_ci`) for databases, tables, and client connections. Never use legacy 3-byte `utf8`/`utf8mb3` (breaks 4-byte Unicode/emoji) or non-transactional `MyISAM`.
* **`[Mandatory]`** Run with strict SQL mode (`STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION`) so invalid dates, overflows, and silent string truncations fail loudly instead of corrupting rows.
* **`[Mandatory]`** Always use parameterized/prepared statements for all query values — never interpolate strings into SQL.

---

## 2. Transactions, Locking & Connection Pooling

* **`[Recommended]`** Keep transactions short and focused on database work only — **never** hold an open MariaDB transaction while making external HTTP calls, sending emails, or running slow subprocesses.
* **`[Recommended]`** Understand InnoDB's default `REPEATABLE READ` gap locking: acquire row locks (`SELECT ... FOR UPDATE`) in a consistent primary-key order when updating multiple rows, and retry transient deadlocks (`ER_LOCK_DEADLOCK` / error `1213`) at the transaction boundary where idempotent.
* **`[Mandatory]`** Use bounded connection pools with explicit `max_connections`, acquire timeout, idle timeout, and liveness checks (`pool_pre_ping` / connection validation) sized safely below MariaDB's server `max_connections` across all replicas.

---

## 3. Schema Design, Indexing & Migrations

* **`[Recommended]`** Define an explicit `PRIMARY KEY` on every InnoDB table (InnoDB clusters table data by the primary key; prefer monotonic keys like `BIGINT UNSIGNED AUTO_INCREMENT` or UUIDv7 over random UUIDv4 primary keys on write-heavy tables to avoid B-tree page fragmentation).
* **`[Recommended]`** Design composite indexes following the leftmost-prefix rule (equality predicates first, range/sort column last) and verify query plans with `EXPLAIN` / `ANALYZE` on representative data volumes.
* **`[Mandatory]`** Ship all schema changes via versioned migrations (Alembic, Django migrations, or `sqlx migrate`). Note that DDL in MariaDB causes an implicit commit — test migrations against realistic table sizes and prefer online `ALGORITHM=INSTANT` / `ALGORITHM=INPLACE` (or expand-and-contract) to avoid locking production tables.
* **`[Recommended]`** Store timestamps in UTC (`DATETIME(6)` or `TIMESTAMP` mindful of the 2038 limit on 32-bit `TIMESTAMP` — prefer `DATETIME(6)` in UTC for future-proof dates) and exact currency values in `DECIMAL(p, s)`, never `FLOAT`/`DOUBLE`.
