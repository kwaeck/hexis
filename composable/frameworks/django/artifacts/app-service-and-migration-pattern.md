# Django Service/Selector Boundary & Safe Migration Pattern

## 1. Purpose

Keep Django views thin, avoid hidden side effects in signals, prevent N+1 query regressions, and keep database migrations safe for zero-downtime deployments.

## 2. Behaviour & Constraints

* Put multi-step state mutations in explicit `services.py` functions wrapped in `@transaction.atomic`.
* Enqueue background tasks inside `transaction.on_commit(...)` so workers never observe uncommitted rows.
* Encapsulate read queries with explicit `select_related` / `prefetch_related` in `selectors.py` or custom `QuerySet` methods.
* Enforce critical uniqueness and domain constraints in `Meta.constraints`.

## 3. Approved Implementation

### Selector (`orders/selectors.py`)

```python
from django.db.models import QuerySet
from orders.models import Order

def list_orders_for_account(*, account_id: int) -> QuerySet[Order]:
    return (
        Order.objects
        .filter(account_id=account_id)
        .select_related("account", "created_by")
        .prefetch_related("line_items")
        .order_by("-created_at")
    )
```

### Service with Atomic Transaction & `on_commit` (`orders/services.py`)

```python
from django.db import transaction
from orders.models import Order, OrderStatus
from orders.tasks import send_order_confirmation

@transaction.atomic
def submit_order(*, order: Order, actor_id: int) -> Order:
    # Lock the row to prevent concurrent double-submission.
    locked = Order.objects.select_for_update().get(pk=order.pk)
    if locked.status != OrderStatus.DRAFT:
        raise ValueError(f"Order {locked.pk} cannot be submitted from status {locked.status}")

    locked.status = OrderStatus.SUBMITTED
    locked.submitted_by_id = actor_id
    locked.save(update_fields=["status", "submitted_by", "updated_at"])

    transaction.on_commit(lambda: send_order_confirmation.delay(locked.pk))
    return locked
```

### Query-Count Regression Test (`orders/tests/test_selectors.py`)

```python
import pytest
from orders.selectors import list_orders_for_account

@pytest.mark.django_db
def test_order_list_avoids_n_plus_one(account, order_factory, django_assert_num_queries):
    order_factory.create_batch(5, account=account)
    with django_assert_num_queries(2):  # 1 for orders+select_related, 1 for prefetch line_items
        orders = list(list_orders_for_account(account_id=account.id))
        for order in orders:
            _ = order.created_by.email
            _ = list(order.line_items.all())
```

### Zero-Downtime Expand-and-Contract Migration Checklist

1. **Deploy 1 (Expand)**: Add new column as `null=True` (or with a non-locking DB default), deploy code that writes to both old and new fields.
2. **Backfill**: Populate existing rows in bounded batches via a management command or batched migration (outside a single giant transaction).
3. **Deploy 2 (Enforce)**: Add `NOT NULL` / `CheckConstraint` / `UniqueConstraint` once all rows are valid and code reads from the new field.
4. **Deploy 3 (Contract)**: Remove the deprecated field only after running application instances no longer reference it.

## 4. Tests & Verification

* Run `uv run python manage.py makemigrations --check --dry-run`, `uv run python manage.py check`, and `uv run pytest`.
