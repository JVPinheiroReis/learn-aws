import json
from typing import Any

import common
import pytest
import user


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


def test_validate_user_create() -> None:
    data, errors = user.validate_user(
        {
            "name": "  Ada Lovelace ",
            "email": " ADA@EXAMPLE.COM ",
            "age": 36,
            "location": " London ",
        }
    )
    assert errors == []
    assert data == {
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "age": 36,
        "location": "London",
    }


def test_validate_user_rejects_invalid_fields() -> None:
    data, errors = user.validate_user({"name": " ", "email": "bad", "age": True})
    assert data is None
    assert len(errors) == 3


def test_validate_user_partial() -> None:
    data, errors = user.validate_user({})
    assert data is None
    assert len(errors) == 2

    data, errors = user.validate_user({}, partial=True)
    assert data is None
    assert errors == ["At least one updatable field is required"]

    data, errors = user.validate_user({"age": None}, partial=True)
    assert data is None
    assert errors == ["age must be a non-negative integer"]

    data, errors = user.validate_user({"location": " Paris "}, partial=True)
    assert errors == []
    assert data == {"location": "Paris"}


def test_user_crud_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTable()
    monkeypatch.setattr(common, "get_table", lambda: fake)

    created = user.create_user(
        {"body": json.dumps({"name": "Ada", "email": "ada@example.com"})},
        None,
    )
    assert created["statusCode"] == 201
    created_body = parse_body(created)
    user_id = created_body["id"]

    listed = user.list_users({}, None)
    assert listed["statusCode"] == 200
    assert parse_body(listed)["count"] == 1

    fetched = user.get_user({"pathParameters": {"id": user_id}}, None)
    assert fetched["statusCode"] == 200
    assert parse_body(fetched)["email"] == "ada@example.com"

    updated = user.update_user(
        {
            "pathParameters": {"id": user_id},
            "body": json.dumps({"location": "London"}),
        },
        None,
    )
    assert updated["statusCode"] == 200
    updated_body = parse_body(updated)
    assert updated_body["location"] == "London"
    assert "updated_at" in updated_body

    deleted = user.delete_user({"pathParameters": {"id": user_id}}, None)
    assert deleted["statusCode"] == 200
    assert parse_body(deleted)["deleted"]["id"] == user_id

    missing = user.get_user({"pathParameters": {"id": user_id}}, None)
    assert missing["statusCode"] == 404
    assert parse_body(missing) == {"errors": ["User not found"]}
