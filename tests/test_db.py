import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import db
import main
import psycopg
import pytest
from fastapi.testclient import TestClient
from mangum import Mangum
from psycopg import errors as pg_errors

client = TestClient(main.app)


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


def test_get_database_url_requires_param_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(db, "_database_url", None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_PARAM", raising=False)
    with pytest.raises(KeyError, match="DATABASE_URL_PARAM"):
        db.get_database_url()


def test_encode_and_decode_next_token() -> None:
    now = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)
    item_id = uuid.UUID("11111111-1111-4111-8111-111111111101")
    token = db.encode_next_token(now, item_id, "users")
    assert db.decode_next_token(token, "users") == (now, item_id)
    assert db.decode_next_token(token, "products") is None
    assert db.decode_next_token("not-valid-base64!", "users") is None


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
                {
                    "id": id1,
                    "name": "Ada",
                    "email": "ada@example.com",
                    "age": None,
                    "location": None,
                    "created_at": t1,
                    "updated_at": None,
                },
                {
                    "id": id2,
                    "name": "Grace",
                    "email": "grace@example.com",
                    "age": 85,
                    "location": "New York",
                    "created_at": t2,
                    "updated_at": None,
                },
            ]
        return [
            {
                "id": id2,
                "name": "Grace",
                "email": "grace@example.com",
                "age": 85,
                "location": "New York",
                "created_at": t2,
                "updated_at": None,
            }
        ]

    monkeypatch.setattr(db, "get_connection", lambda: FakeConnection(handler))

    first = client.get("/users?limit=1")
    assert first.status_code == 200
    body = first.json()
    assert body["count"] == 1
    assert "next_token" in body
    assert "age" in body["items"][0]
    assert body["items"][0]["age"] is None
    assert calls[0][1] == (2,)

    second = client.get(f"/users?next_token={body['next_token']}")
    assert second.status_code == 200
    assert calls[1][1] == (t1, id1, 26)
    assert "next_token" not in second.json()

    wrong_table = client.get(f"/products?next_token={body['next_token']}")
    assert wrong_table.status_code == 400
    assert wrong_table.json() == {"errors": ["Invalid next_token"]}


@pytest.mark.parametrize("bad_limit", ["0", "101", "abc"])
def test_list_items_rejects_invalid_limit(bad_limit: str) -> None:
    response = client.get(f"/users?limit={bad_limit}")
    assert response.status_code == 422
    assert "errors" in response.json()


def test_insert_item_unique_violation_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(query: Any, params: tuple[Any, ...]) -> Any:
        raise pg_errors.UniqueViolation("duplicate key")

    monkeypatch.setattr(db, "get_connection", lambda: FakeConnection(handler))

    response = client.post(
        "/users",
        json={"name": "Ada", "email": "ada@example.com"},
    )
    assert response.status_code == 409
    assert response.json() == {"errors": ["Email already exists"]}


def test_update_item_not_found_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db,
        "get_connection",
        lambda: FakeConnection(lambda query, params: None),
    )

    response = client.patch(
        "/users/11111111-1111-4111-8111-111111111101",
        json={"name": "Alice"},
    )
    assert response.status_code == 404
    assert response.json() == {"errors": ["User not found"]}


def test_database_error_returns_500(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(query: Any, params: tuple[Any, ...]) -> Any:
        raise psycopg.OperationalError("connection failed")

    monkeypatch.setattr(db, "get_connection", lambda: FakeConnection(handler))

    response = client.get("/users")
    assert response.status_code == 500
    assert response.json() == {"errors": ["Failed to list users"]}


def test_health_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    default_response = client.get("/health")
    assert default_response.status_code == 200
    assert default_response.json() == {"status": "ok", "environment": "local"}

    monkeypatch.setenv("ENVIRONMENT", "dev")
    env_response = client.get("/health")
    assert env_response.status_code == 200
    assert env_response.json() == {"status": "ok", "environment": "dev"}


def test_mangum_handles_http_api_v2_event(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "dev")
    event = {
        "version": "2.0",
        "routeKey": "GET /health",
        "rawPath": "/health",
        "rawQueryString": "",
        "headers": {"accept": "application/json"},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": "/health",
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "pytest",
            }
        },
        "isBase64Encoded": False,
    }
    context: Any = {}
    response = main.handler(event, context)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"status": "ok", "environment": "dev"}


def test_openapi_schema_and_mangum_handler() -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assert "/health" in paths
    assert "/users" in paths
    assert "/users/{user_id}" in paths
    assert "/products" in paths
    assert "/products/{product_id}" in paths
    assert "ErrorResponse" in schema["components"]["schemas"]
    assert isinstance(main.handler, Mangum)
