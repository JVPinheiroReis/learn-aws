import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Any, Self

import common
import pytest
from psycopg import errors as pg_errors


class FakeCursor:
    def __init__(self, handler: Callable[[Any, tuple[Any, ...]], Any]) -> None:
        self._handler = handler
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
        self._result = self._handler(query, params)

    def fetchone(self) -> Any:
        return self._result

    def fetchall(self) -> list[Any]:
        return self._result if isinstance(self._result, list) else []


class FakeConnection:
    def __init__(self, handler: Callable[[Any, tuple[Any, ...]], Any]) -> None:
        self._handler = handler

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
        return FakeCursor(self._handler)


def parse_body(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])


def test_json_default_handles_postgres_types() -> None:
    item_id = uuid.UUID("11111111-1111-4111-8111-111111111101")
    now = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)
    assert common.json_default(Decimal(10)) == 10
    assert common.json_default(Decimal("10.5")) == 10.5
    assert common.json_default(item_id) == str(item_id)
    assert common.json_default(now) == now.isoformat()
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
    valid = uuid.UUID("11111111-1111-4111-8111-111111111101")
    assert common.get_path_id({}, "user") == (None, "User id is required")
    assert common.get_path_id({"pathParameters": {"id": "   "}}, "user") == (
        None,
        "User id is required",
    )
    assert common.get_path_id({"pathParameters": {"id": "not-a-uuid"}}, "user") == (
        None,
        "Invalid user id",
    )
    assert common.get_path_id({"pathParameters": {"id": f" {valid} "}}, "user") == (
        valid,
        None,
    )


def test_list_items_keyset_pagination(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, tuple[Any, ...]]] = []
    t1 = datetime(2026, 12, 22, 20, 1, tzinfo=UTC)
    t2 = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)
    id1 = uuid.UUID("11111111-1111-4111-8111-111111111101")
    id2 = uuid.UUID("11111111-1111-4111-8111-111111111102")

    def handler(query: Any, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        calls.append((query, params))
        if len(calls) == 1:
            return [
                {"id": id1, "created_at": t1},
                {"id": id2, "created_at": t2},
            ]
        return [{"id": id2, "created_at": t2}]

    monkeypatch.setattr(common, "get_connection", lambda: FakeConnection(handler))

    first = common.list_items(
        {"queryStringParameters": {"limit": "1"}},
        "users",
        ("id", "created_at"),
        "user",
    )
    assert first["statusCode"] == 200
    body = parse_body(first)
    assert body["count"] == 1
    assert "next_token" in body
    assert calls[0][1] == (2,)

    second = common.list_items(
        {"queryStringParameters": {"next_token": body["next_token"]}},
        "users",
        ("id", "created_at"),
        "user",
    )
    assert second["statusCode"] == 200
    assert calls[1][1] == (t1, id1, 26)
    assert "next_token" not in parse_body(second)

    wrong_table = common.list_items(
        {"queryStringParameters": {"next_token": body["next_token"]}},
        "products",
        ("id", "created_at"),
        "product",
    )
    assert wrong_table["statusCode"] == 400
    assert parse_body(wrong_table) == {"errors": ["Invalid next_token"]}


@pytest.mark.parametrize("bad_limit", ["0", "101", "abc"])
def test_list_items_rejects_invalid_limit(bad_limit: str) -> None:
    response = common.list_items(
        {"queryStringParameters": {"limit": bad_limit}},
        "users",
        ("id", "created_at"),
        "user",
    )
    assert response["statusCode"] == 400
    assert "errors" in parse_body(response)


def test_insert_item_unique_violation_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(query: Any, params: tuple[Any, ...]) -> Any:
        raise pg_errors.UniqueViolation("duplicate key")

    monkeypatch.setattr(common, "get_connection", lambda: FakeConnection(handler))

    response = common.insert_item(
        "users",
        ("id", "email"),
        {"email": "ada@example.com"},
        "user",
        unique_error="Email already exists",
    )
    assert response["statusCode"] == 409
    assert parse_body(response) == {"errors": ["Email already exists"]}


def test_update_item_not_found_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        common,
        "get_connection",
        lambda: FakeConnection(lambda query, params: None),
    )

    response = common.update_item_by_id(
        {
            "pathParameters": {"id": "11111111-1111-4111-8111-111111111101"},
            "body": '{"name": "Alice"}',
        },
        "users",
        ("id", "name"),
        "user",
        lambda payload: (payload, []),
    )
    assert response["statusCode"] == 404
    assert parse_body(response) == {"errors": ["User not found"]}
