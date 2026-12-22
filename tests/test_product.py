import json
from decimal import Decimal
from typing import Any

import common
import product
import pytest


class FakeTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put_item(self, Item: dict[str, Any]) -> dict[str, Any]:
        self.items[(Item["id"], Item["type"])] = Item
        return {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        return {"Items": list(self.items.values())}

    def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
        item = self.items.get((Key["id"], Key["type"]))
        return {"Item": item} if item else {}

    def update_item(
        self,
        Key: dict[str, str],
        ExpressionAttributeNames: dict[str, str],
        ExpressionAttributeValues: dict[str, Any],
        **kwargs: Any,
    ) -> dict[str, Any]:
        from botocore.exceptions import ClientError

        key = (Key["id"], Key["type"])
        if key not in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": ""}},
                "UpdateItem",
            )
        item = dict(self.items[key])
        for index in range(len(ExpressionAttributeValues)):
            field = ExpressionAttributeNames[f"#f{index}"]
            item[field] = ExpressionAttributeValues[f":v{index}"]
        self.items[key] = item
        return {"Attributes": item}

    def delete_item(self, Key: dict[str, str], **kwargs: Any) -> dict[str, Any]:
        deleted = self.items.pop((Key["id"], Key["type"]), None)
        return {"Attributes": deleted} if deleted else {}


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
    fake = FakeTable()
    monkeypatch.setattr(common, "get_table", lambda: fake)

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
    assert "updated_at" in updated_body

    deleted = product.delete_product({"pathParameters": {"id": product_id}}, None)
    assert deleted["statusCode"] == 200
    assert parse_body(deleted)["deleted"]["id"] == product_id

    missing = product.get_product({"pathParameters": {"id": product_id}}, None)
    assert missing["statusCode"] == 404
    assert parse_body(missing) == {"errors": ["Product not found"]}
