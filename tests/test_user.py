import json
import uuid
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import common
import pytest
import user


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
                "email": params[1],
                "age": None,
                "location": None,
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
                    "location": params[0],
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
    store: dict[uuid.UUID, dict[str, Any]] = {}
    monkeypatch.setattr(common, "get_connection", lambda: FakeConnection(store))

    created = user.create_user(
        {"body": json.dumps({"name": "Ada", "email": "ada@example.com"})},
        None,
    )
    assert created["statusCode"] == 201
    user_id = parse_body(created)["id"]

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
    assert updated_body["updated_at"] is not None

    deleted = user.delete_user({"pathParameters": {"id": user_id}}, None)
    assert deleted["statusCode"] == 200
    assert parse_body(deleted)["deleted"]["id"] == user_id

    missing = user.get_user({"pathParameters": {"id": user_id}}, None)
    assert missing["statusCode"] == 404
    assert parse_body(missing) == {"errors": ["User not found"]}
