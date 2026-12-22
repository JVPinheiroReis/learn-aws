import json
from decimal import Decimal
from typing import Any

import common
import pytest
from botocore.exceptions import ClientError


class FakeTable:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.next_response: dict[str, Any] = {}
        self.next_error: Exception | None = None

    def _handle(self, method: str, kwargs: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((method, kwargs))
        if self.next_error is not None:
            raise self.next_error
        return self.next_response

    def put_item(self, **kwargs: Any) -> dict[str, Any]:
        return self._handle("put_item", kwargs)

    def query(self, **kwargs: Any) -> dict[str, Any]:
        return self._handle("query", kwargs)

    def get_item(self, **kwargs: Any) -> dict[str, Any]:
        return self._handle("get_item", kwargs)

    def update_item(self, **kwargs: Any) -> dict[str, Any]:
        return self._handle("update_item", kwargs)

    def delete_item(self, **kwargs: Any) -> dict[str, Any]:
        return self._handle("delete_item", kwargs)


def parse_body(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])


def test_json_default_handles_decimal() -> None:
    assert common.json_default(Decimal(10)) == 10
    assert common.json_default(Decimal("10.5")) == 10.5
    with pytest.raises(TypeError):
        common.json_default(object())


def test_parse_json_body() -> None:
    assert common.parse_json_body({}) == (None, "Request body is required")
    assert common.parse_json_body({"body": "{bad"}) == (None, "Invalid JSON body")
    assert common.parse_json_body({"body": "[]"}) == (
        None,
        "Request body must be a JSON object",
    )
    assert common.parse_json_body({"body": '{"a": 1}'}) == ({"a": 1}, None)


def test_get_path_id() -> None:
    assert common.get_path_id({}) is None
    assert common.get_path_id({"pathParameters": {"id": "   "}}) is None
    assert common.get_path_id({"pathParameters": {"id": " abc "}}) == "abc"


def test_list_items_queries_index_and_paginates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeTable()
    fake.next_response = {
        "Items": [{"id": "1", "type": "USER"}],
        "LastEvaluatedKey": {"id": "1", "type": "USER"},
    }
    monkeypatch.setattr(common, "get_table", lambda: fake)

    first = common.list_items({"queryStringParameters": {"limit": "1"}}, "USER", "user")
    assert first["statusCode"] == 200
    body = parse_body(first)
    assert body["count"] == 1
    assert "next_token" in body
    assert fake.calls[0][0] == "query"
    assert fake.calls[0][1]["IndexName"] == "TypeIndex"
    assert fake.calls[0][1]["Limit"] == 1

    second = common.list_items(
        {"queryStringParameters": {"next_token": body["next_token"]}},
        "USER",
        "user",
    )
    assert second["statusCode"] == 200
    assert fake.calls[1][1]["ExclusiveStartKey"] == {"id": "1", "type": "USER"}

    wrong_type = common.list_items(
        {"queryStringParameters": {"next_token": body["next_token"]}},
        "PRODUCT",
        "product",
    )
    assert wrong_type["statusCode"] == 400
    assert parse_body(wrong_type) == {"errors": ["Invalid next_token"]}


@pytest.mark.parametrize("bad_limit", ["0", "101", "abc"])
def test_list_items_rejects_invalid_limit(bad_limit: str) -> None:
    response = common.list_items(
        {"queryStringParameters": {"limit": bad_limit}},
        "USER",
        "user",
    )
    assert response["statusCode"] == 400
    assert "errors" in parse_body(response)


def test_update_item_not_found_on_condition_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeTable()
    fake.next_error = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "missing"}},
        "UpdateItem",
    )
    monkeypatch.setattr(common, "get_table", lambda: fake)

    response = common.update_item_by_id(
        {"pathParameters": {"id": "1"}, "body": '{"name": "Alice"}'},
        "USER",
        "user",
        lambda payload: (payload, []),
    )
    assert response["statusCode"] == 404
    assert parse_body(response) == {"errors": ["User not found"]}
