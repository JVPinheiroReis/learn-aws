import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Any, Self

import db
import main
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from schemas import ProductCreate, ProductUpdate

client = TestClient(main.app)


class FakeCursor:
    def __init__(self, store: dict[uuid.UUID, dict[str, Any]]) -> None:
        self._store = store
        self._result: Any = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        return False

    def execute(self, query: Any, params: tuple[Any, ...] = ()) -> None:
        text = query.as_string()
        if text.startswith("INSERT INTO"):
            item_id = uuid.uuid4()
            row = {
                "id": item_id,
                "name": params[0],
                "price": params[1],
                "description": None,
                "created_at": datetime(2026, 12, 22, 20, 0, tzinfo=UTC),
                "updated_at": None,
            }
            self._store[item_id] = row
            self._result = row
        elif text.startswith("SELECT") and "WHERE id = " in text:
            self._result = self._store.get(params[0])
        elif text.startswith("SELECT"):
            self._result = list(self._store.values())[: params[-1]]
        elif text.startswith("UPDATE"):
            item_id = params[-1]
            row = self._store.get(item_id)
            if row is not None:
                updated = {
                    **row,
                    "price": params[0],
                    "updated_at": datetime(2026, 12, 22, 20, 5, tzinfo=UTC),
                }
                self._store[item_id] = updated
                self._result = updated
            else:
                self._result = None
        elif text.startswith("DELETE"):
            self._result = self._store.pop(params[0], None)

    def fetchone(self) -> Any:
        return self._result

    def fetchall(self) -> list[Any]:
        return self._result if isinstance(self._result, list) else []


class FakeConnection:
    def __init__(self, store: dict[uuid.UUID, dict[str, Any]]) -> None:
        self._store = store

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        return False

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._store)


def test_validate_product_create() -> None:
    payload = ProductCreate.model_validate(
        {"name": " Keyboard ", "price": 99.95, "description": " Mechanical "}
    )
    assert payload.model_dump() == {
        "name": "Keyboard",
        "price": Decimal("99.95"),
        "description": "Mechanical",
    }


@pytest.mark.parametrize("bad_price", [True, 0, -5, float("nan"), float("inf"), "10"])
def test_validate_product_rejects_invalid_price(bad_price: Any) -> None:
    with pytest.raises(
        ValidationError, match="price is required and must be a positive number"
    ):
        ProductCreate.model_validate({"name": "Item", "price": bad_price})


def test_validate_product_rejects_oversized_fields() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ProductCreate.model_validate(
            {"name": "a" * 256, "price": 10, "description": "b" * 2001}
        )
    assert len(exc_info.value.errors()) == 2


def test_validate_product_partial() -> None:
    with pytest.raises(
        ValidationError, match="At least one updatable field is required"
    ):
        ProductUpdate.model_validate({})

    with pytest.raises(ValidationError, match="description cannot be null"):
        ProductUpdate.model_validate({"description": None})

    payload = ProductUpdate.model_validate({"price": 42})
    assert payload.model_dump(exclude_unset=True) == {"price": Decimal(42)}


def test_product_crud_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[uuid.UUID, dict[str, Any]] = {}
    monkeypatch.setattr(db, "get_connection", lambda: FakeConnection(store))

    created = client.post("/products", json={"name": "Mouse", "price": 25.5})
    assert created.status_code == 201
    created_body = created.json()
    product_id = created_body["id"]
    assert created_body["price"] == 25.5
    assert isinstance(created_body["price"], float)

    listed = client.get("/products")
    assert listed.status_code == 200
    listed_body = listed.json()
    assert listed_body["count"] == 1
    assert "next_token" not in listed_body

    fetched = client.get(f"/products/{product_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Mouse"

    updated = client.patch(f"/products/{product_id}", json={"price": 30})
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["price"] == 30
    assert isinstance(updated_body["price"], int)
    assert updated_body["updated_at"] is not None

    deleted = client.delete(f"/products/{product_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"]["id"] == product_id

    missing = client.get(f"/products/{product_id}")
    assert missing.status_code == 404
    assert missing.json() == {"errors": ["Product not found"]}
