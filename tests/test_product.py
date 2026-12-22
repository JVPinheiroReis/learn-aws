import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Any, Self

import common
import product
import pytest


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


def parse_body(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])


def test_validate_product_create() -> None:
    data, errors = product.validate_product(
        {"name": " Keyboard ", "price": 99.95, "description": " Mechanical "}
    )
    assert errors == []
    assert data == {
        "name": "Keyboard",
        "price": Decimal("99.95"),
        "description": "Mechanical",
    }


@pytest.mark.parametrize("bad_price", [True, 0, -5, float("nan"), float("inf"), "10"])
def test_validate_product_rejects_invalid_price(bad_price: Any) -> None:
    data, errors = product.validate_product({"name": "Item", "price": bad_price})
    assert data is None
    assert errors == ["price is required and must be a positive number"]


def test_validate_product_partial() -> None:
    data, errors = product.validate_product({}, partial=True)
    assert data is None
    assert errors == ["At least one updatable field is required"]

    data, errors = product.validate_product({"description": None}, partial=True)
    assert data is None
    assert errors == ["description must be a non-empty string"]

    data, errors = product.validate_product({"price": 42}, partial=True)
    assert errors == []
    assert data == {"price": Decimal(42)}


def test_product_crud_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[uuid.UUID, dict[str, Any]] = {}
    monkeypatch.setattr(common, "get_connection", lambda: FakeConnection(store))

    created = product.create_product(
        {"body": json.dumps({"name": "Mouse", "price": 25.5})},
        None,
    )
    assert created["statusCode"] == 201
    created_body = parse_body(created)
    product_id = created_body["id"]
    assert created_body["price"] == 25.5

    listed = product.list_products({}, None)
    assert listed["statusCode"] == 200
    assert parse_body(listed)["count"] == 1

    fetched = product.get_product({"pathParameters": {"id": product_id}}, None)
    assert fetched["statusCode"] == 200
    assert parse_body(fetched)["name"] == "Mouse"

    updated = product.update_product(
        {
            "pathParameters": {"id": product_id},
            "body": json.dumps({"price": 30}),
        },
        None,
    )
    assert updated["statusCode"] == 200
    updated_body = parse_body(updated)
    assert updated_body["price"] == 30
    assert updated_body["updated_at"] is not None

    deleted = product.delete_product({"pathParameters": {"id": product_id}}, None)
    assert deleted["statusCode"] == 200
    assert parse_body(deleted)["deleted"]["id"] == product_id

    missing = product.get_product({"pathParameters": {"id": product_id}}, None)
    assert missing["statusCode"] == 404
    assert parse_body(missing) == {"errors": ["Product not found"]}
