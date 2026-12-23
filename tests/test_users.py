import uuid
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import db
import main
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from schemas import UserCreate, UserUpdate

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


def test_validate_user_create() -> None:
    payload = UserCreate.model_validate(
        {
            "name": "  Ada Lovelace ",
            "email": " ADA@EXAMPLE.COM ",
            "age": 36,
            "location": " London ",
        }
    )
    assert payload.model_dump() == {
        "name": "Ada Lovelace",
        "email": "ada@example.com",
        "age": 36,
        "location": "London",
    }


def test_validate_user_rejects_invalid_fields() -> None:
    with pytest.raises(ValidationError) as exc_info:
        UserCreate.model_validate({"name": " ", "email": "bad", "age": True})
    assert len(exc_info.value.errors()) == 3

    with pytest.raises(ValidationError) as exc_info:
        UserCreate.model_validate(
            {
                "name": "a" * 256,
                "email": f"{'a' * 245}@example.com",
                "location": "b" * 256,
            }
        )
    assert len(exc_info.value.errors()) == 3


def test_validate_user_partial() -> None:
    with pytest.raises(ValidationError):
        UserCreate.model_validate({})

    with pytest.raises(
        ValidationError, match="At least one updatable field is required"
    ):
        UserUpdate.model_validate({})

    with pytest.raises(ValidationError, match="age cannot be null"):
        UserUpdate.model_validate({"age": None})

    payload = UserUpdate.model_validate({"location": " Paris "})
    assert payload.model_dump(exclude_unset=True) == {"location": "Paris"}


def test_user_validation_error_responses() -> None:
    bad_json = client.post(
        "/users",
        content="{bad",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 422
    assert "errors" in bad_json.json()

    bad_uuid = client.get("/users/not-a-uuid")
    assert bad_uuid.status_code == 422
    assert "errors" in bad_uuid.json()

    empty_patch = client.patch(
        "/users/11111111-1111-4111-8111-111111111101",
        json={},
    )
    assert empty_patch.status_code == 422
    assert empty_patch.json() == {
        "errors": ["At least one updatable field is required"]
    }

    null_patch = client.patch(
        "/users/11111111-1111-4111-8111-111111111101",
        json={"age": None},
    )
    assert null_patch.status_code == 422
    assert null_patch.json() == {"errors": ["age cannot be null"]}


def test_user_crud_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[uuid.UUID, dict[str, Any]] = {}
    monkeypatch.setattr(db, "get_connection", lambda: FakeConnection(store))

    created = client.post("/users", json={"name": "Ada", "email": "ada@example.com"})
    assert created.status_code == 201
    user_id = created.json()["id"]

    listed = client.get("/users")
    assert listed.status_code == 200
    listed_body = listed.json()
    assert listed_body["count"] == 1
    assert "next_token" not in listed_body

    fetched = client.get(f"/users/{user_id}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "ada@example.com"

    updated = client.patch(f"/users/{user_id}", json={"location": "London"})
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["location"] == "London"
    assert updated_body["updated_at"] is not None

    deleted = client.delete(f"/users/{user_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"]["id"] == user_id

    missing = client.get(f"/users/{user_id}")
    assert missing.status_code == 404
    assert missing.json() == {"errors": ["User not found"]}
