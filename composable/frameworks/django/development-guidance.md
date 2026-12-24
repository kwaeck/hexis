# Python Django — Development Guidance

Django-specific engineering practices designed to compose with `engineering-foundations`. Uses the same four normativity levels: `[Mandatory]`, `[Recommended]`, `[Investigate]`, and `[Context-dependent]`.

---

## 1. Environment, Project Layout & App Boundaries

* **`[Mandatory]`** Manage dependencies with `pyproject.toml` and a lockfile (`uv` + `uv.lock` preferred) inside a project-local virtual environment — never install packages into system Python.
* **`[Recommended]`** Design Django apps around cohesive business domains (`billing`, `accounts`, `catalog`) rather than splitting by technical layer (`models_app`, `views_app`) or creating a new app for every single model.
* **`[Recommended]`** Separate business logic cleanly from HTTP views and model definitions:
  * **Models (`models.py`)**: Schema, DB constraints (`CheckConstraint`, `UniqueConstraint`), indexes, and small model-local invariants/custom `QuerySet` methods.
  * **Services (`services.py`)**: State-mutating domain operations wrapped in `@transaction.atomic` where multi-table invariants apply.
  * **Selectors (`selectors.py`)**: Read-only query helpers encapsulating `select_related` / `prefetch_related` / filtering so views stay thin.
  * **Views / API endpoints (`views.py` / `api.py`)**: Auth/permission checks, form/schema validation, calling services/selectors, and rendering responses.
* **`[Investigate]`** Implicit side effects hidden in Django `signals` (`post_save`, `pre_delete`) for core domain workflows. Signals obscure control flow, complicate testing, and fail silently on bulk operations (`bulk_create`, `QuerySet.update`). Prefer explicit service calls; reserve signals for decoupled cross-cutting hooks (e.g., cache invalidation or third-party app integration).

---

## 2. Configuration & 12-Factor Settings

* **`[Mandatory]`** Never commit `SECRET_KEY`, database credentials, API keys, or `DEBUG = True` production defaults. Load environment-specific configuration via `django-environ` or `pydantic-settings` and fail fast on missing required variables.
* **`[Mandatory]`** Always set `ALLOWED_HOSTS` explicitly in non-debug environments, and enforce HTTPS/cookie security flags (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`) in production settings.
* **`[Recommended]`** Use a single clear settings module (or minimal `base.py` + thin `dev.py`/`prod.py`/`test.py`) driven by environment variables rather than sprawling inheritance trees of settings files.

---

## 3. ORM Hygiene, Constraints & Safe Migrations

* **`[Mandatory]`** Define a custom user model (`AUTH_USER_MODEL` inheriting `AbstractUser` or `AbstractBaseUser`) **before** creating the initial migration of any new project. Retrofitting a custom user model later is notoriously painful.
* **`[Mandatory]`** Enforce critical data invariants at the database level (`UniqueConstraint`, `CheckConstraint`, `null=False`, proper `on_delete` policies) in addition to form/serializer validation. Application-only validation cannot prevent race conditions or direct DB writes.
* **`[Mandatory]`** Never use raw string formatting/interpolation in `RawSQL`, `.extra()`, or `cursor.execute()`; always pass parameters as a sequence/mapping.
* **`[Recommended]`** Prevent N+1 queries proactively with `select_related` (for `ForeignKey`/`OneToOneField`), `prefetch_related` (for reverse/M2M relations), `.only()`/`.defer()` where appropriate, and `assertNumQueries` in critical view tests.
* **`[Recommended]`** Follow expand-and-contract for zero-downtime migrations on live production databases (add nullable column → backfill in batches → add constraint/non-null → remove old column in a later deploy), and never edit already-deployed migrations.
* **`[Investigate]`** `.count()` vs `len(qs)` confusion, loading huge QuerySets into memory without `.iterator()`, or running long data migrations inside a single table-locking transaction.

---

## 4. Views, Forms, Templates & APIs

* **`[Context-dependent]`** Match the presentation/API stack to the product:
  * **Server-rendered interactive web apps**: Django templates + Django Forms + **HTMX** (and Alpine.js where small client-side UI state is needed) — minimal build complexity and strong productivity.
  * **Typed JSON APIs**: **Django Ninja** (Pydantic v2 + OpenAPI, fast ergonomics) or **Django REST Framework (DRF)** (mature ecosystem, viewsets, browsable API, rich third-party auth/filtering).
* **`[Recommended]`** Always validate user input through Django `Form`/`ModelForm`, DRF `Serializer`, or Django Ninja `Schema` — never assign `request.POST` or `request.data` fields directly onto models.
* **`[Recommended]`** Return explicit pagination on every collection endpoint or list view; never return unbounded table dumps.

---

## 5. Security & Django Admin Discipline

* **`[Mandatory]`** Keep Django's CSRF middleware enabled; never apply `@csrf_exempt` unless the endpoint is stateless token-authenticated (e.g., signed webhook with HMAC verification or bearer-token API).
* **`[Mandatory]`** Never pass untrusted user input into `mark_safe()`, `|safe`, or `format_html()` with unescaped string interpolation — use `format_html("<span>{}</span>", value)` so Django escapes arguments.
* **`[Mandatory]`** Enforce object-level authorization in views/services (`queryset.filter(owner=request.user)` or explicit permission checks) — `@login_required` alone does not prevent IDOR (Insecure Direct Object Reference).
* **`[Recommended]`** Treat **Django Admin** as an internal operations tool, not a customer-facing UI. Configure `list_select_related`, `raw_id_fields` / `autocomplete_fields` on large foreign keys (to avoid loading 100k rows into a `<select>`), and `readonly_fields` for audit/derived data.

---

## 6. Background Jobs & Caching

* **`[Mandatory]`** Never send emails, call slow third-party HTTP APIs, generate large PDFs/exports, or run heavy batch jobs synchronously inside a Django HTTP request handler.
* **`[Recommended]`** Enqueue background jobs **after** the database transaction commits using `transaction.on_commit(lambda: my_task.delay(obj.id))` so workers never read uncommitted or rolled-back rows.
* **`[Recommended]`** Pass primary keys / scalar IDs to background tasks rather than pickled ORM instances, and design tasks to be idempotent.

---

## 7. Static Analysis, Formatting & Testing

* **`[Mandatory]`** Run `ruff format`, `ruff check`, and `python manage.py check` (plus `--deploy` in release CI) and ensure no unapplied/missing migrations exist (`python manage.py makemigrations --check --dry-run`).
* **`[Recommended]`** Use `pytest` + `pytest-django` (or Django's built-in `TestCase`) with `factory-boy` / `model-bakery` for concise test fixtures, and use `django_assert_num_queries` on list/detail views to lock in N+1 prevention.
* **`[Recommended]`** Adopt `mypy` with `django-stubs` (or `pyright`) for type safety across services, selectors, and typed APIs.
