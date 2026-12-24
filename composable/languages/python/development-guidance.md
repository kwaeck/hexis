# Python — Development Guidance

Idiomatic Python engineering practices shared across CLI tools, libraries, FastAPI services, and Django apps. Assumes `engineering-foundations` is active.

---

## 1. Environments, Packaging & Project Layout

* **`[Mandatory]`** Never run bare `pip install` against system Python (respect PEP 668 externally managed environments). Always use a project-local virtual environment managed via **`uv`** (`pyproject.toml` + `uv.lock`) or an already-standardized lockfile manager (Poetry/Hatch).
* **`[Recommended]`** Use the `src/` layout (`src/<package>/`) for libraries and multi-module services so tests import the installed package rather than accidentally shadowing it from the repo root.
* **`[Recommended]`** Pin `requires-python` in `pyproject.toml` and commit the lockfile for all deployable applications.

---

## 2. Static Typing & Data Modeling

* **`[Recommended]`** Type-annotate all public function signatures, class attributes, and module boundaries using modern Python syntax (`list[str]`, `dict[str, int]`, `T | None`, `collections.abc.Sequence`).
* **`[Recommended]`** Run `mypy` or `pyright` in CI. Avoid `Any` at internal boundaries; narrow external/untrusted payloads at the edge using **Pydantic v2** or explicit validation.
* **`[Recommended]`** Prefer `@dataclass(frozen=True, slots=True)` for internal value objects and **Pydantic v2** `BaseModel` for external wire/config/file boundaries. Avoid passing deeply nested untyped `dict[str, Any]` bags between modules.

---

## 3. Error Handling, Resources & Concurrency

* **`[Mandatory]`** Never use bare `except:` or silent `except Exception: pass`. Catch specific exception classes, preserve causal chains (`raise DomainError(...) from exc`), and clean up resources with context managers (`with` / `async with`).
* **`[Mandatory]`** Never run blocking I/O (`requests`, blocking DB drivers, `time.sleep`, heavy CPU loops) inside an `asyncio` event loop; use async-native clients or offload blocking work via `asyncio.to_thread` / worker pools.
* **`[Recommended]`** Use `pathlib.Path` for filesystem paths and `subprocess.run([program, ...], check=True, timeout=...)` (argument list, never `shell=True` with untrusted input).
* **`[Recommended]`** Avoid mutable default arguments (`def f(items: list[str] = [])`), import-time network/DB side effects, and circular imports.

---

## 4. Logging, Configuration & Security

* **`[Recommended]`** Use `structlog` (or JSON-formatted stdlib `logging`) with structured key-value fields rather than `print()` in services and libraries. Configure log handlers in the application entry point only — never in library modules.
* **`[Mandatory]`** Load secrets and environment configuration via `pydantic-settings` (`SecretStr`) or explicit environment loaders; never commit `.env` files containing real credentials.

---

## 5. Formatting, Linting & Testing

* **`[Mandatory]`** Run `ruff format --check`, `ruff check`, static type checking (`mypy` or `pyright`), and `pytest` before considering work complete.
* **`[Recommended]`** Prefer `pytest` fixtures over heavy inheritance-based test classes, use `tmp_path` for isolated filesystem tests, and add `hypothesis` property tests for parsers, serializers, and complex invariants.
