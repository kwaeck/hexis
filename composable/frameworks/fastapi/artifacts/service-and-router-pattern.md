# FastAPI App Factory, Router → Service Separation & Testing Pattern

## 1. Purpose

Demonstrate a clean, testable FastAPI boundary that keeps HTTP transport concerns separate from domain logic, manages shared resources via `lifespan`, and validates contracts end-to-end with `httpx.AsyncClient`.

## 2. Behaviour & Constraints

* Routers handle HTTP parsing, auth/DI wiring, status codes, and response DTO serialization — never raw SQL or business rules.
* Services raise typed domain exceptions; centralized exception handlers map them to consistent HTTP error payloads.
* Shared async clients and DB engines are initialized and closed in `lifespan`.

## 3. Approved Implementation

### Domain Error & Service (`items/service.py`)

```python
from dataclasses import dataclass

class ItemNotFoundError(Exception):
    def __init__(self, item_id: str) -> None:
        super().__init__(f"Item '{item_id}' was not found")
        self.item_id = item_id

@dataclass(frozen=True)
class ItemRecord:
    id: str
    name: str

class ItemService:
    def __init__(self, repo: "ItemRepository") -> None:
        self._repo = repo

    async def get_item(self, item_id: str) -> ItemRecord:
        item = await self._repo.find_by_id(item_id)
        if item is None:
            raise ItemNotFoundError(item_id)
        return item
```

### Pydantic v2 DTOs & Thin Router (`items/router.py`)

```python
from typing import Annotated
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str

router = APIRouter(prefix="/items", tags=["items"])

@router.get("/{item_id}", response_model=ItemResponse)
async def read_item(
    item_id: str,
    service: Annotated[ItemService, Depends(get_item_service)],
) -> ItemResponse:
    record = await service.get_item(item_id)
    return ItemResponse.model_validate(record)
```

### App Factory, `lifespan` & Exception Handler (`main.py`)

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import httpx

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    try:
        yield
    finally:
        await app.state.http.aclose()

def create_app() -> FastAPI:
    app = FastAPI(title="Example Service", lifespan=lifespan)

    @app.exception_handler(ItemNotFoundError)
    async def handle_not_found(_request: Request, exc: ItemNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": "item_not_found", "detail": str(exc)},
        )

    app.include_router(router)
    return app
```

### Integration Test (`tests/test_items.py`)

```python
import pytest
from httpx import ASGITransport, AsyncClient

@pytest.mark.anyio
async def test_missing_item_returns_404(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/items/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"] == "item_not_found"
```

## 4. Tests & Verification

* Run `uv run ruff format --check && uv run ruff check && uv run mypy src tests && uv run pytest`.

## 5. Known Limitations

* `ASGITransport` does not execute `lifespan` automatically; wrap tests with `asgi-lifespan` (`LifespanManager`) when testing lifespan-managed state.
