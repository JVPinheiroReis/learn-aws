import base64
import binascii
import json
import logging
import os
import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

import boto3
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.rows import dict_row

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
DEFAULT_DATABASE_URL_PARAM = "/learn-aws/database-url"

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_database_url: str | None = None


def get_database_url() -> str:
    global _database_url
    direct_url = os.environ.get("DATABASE_URL")
    if direct_url:
        return direct_url
    if _database_url is None:
        param_name = os.environ.get("DATABASE_URL_PARAM", DEFAULT_DATABASE_URL_PARAM)
        response = boto3.client("ssm").get_parameter(
            Name=param_name,
            WithDecryption=True,
        )
        _database_url = str(response["Parameter"]["Value"])
    return _database_url


def get_connection() -> psycopg.Connection[dict[str, Any]]:
    return psycopg.Connection[dict[str, Any]].connect(
        get_database_url(),
        row_factory=dict_row,
        prepare_threshold=None,
    )


def json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def json_response(status_code: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=json_default),
    }


def error_response(status_code: int, *messages: str) -> dict[str, Any]:
    return json_response(status_code, {"errors": list(messages)})


def parse_json_body(
    event: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    raw_body = event.get("body")
    if not raw_body:
        return None, "Request body is required"

    try:
        parsed = json.loads(raw_body)
    except TypeError, json.JSONDecodeError:
        return None, "Invalid JSON body"

    if not isinstance(parsed, dict):
        return None, "Request body must be a JSON object"

    return parsed, None


def get_path_id(
    event: dict[str, Any],
    entity_label: str,
) -> tuple[uuid.UUID | None, str | None]:
    path_params = event.get("pathParameters")
    if not isinstance(path_params, dict):
        return None, f"{entity_label.capitalize()} id is required"
    raw_id = path_params.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        return None, f"{entity_label.capitalize()} id is required"
    try:
        return uuid.UUID(raw_id.strip()), None
    except ValueError:
        return None, f"Invalid {entity_label} id"


def encode_next_token(created_at: datetime, item_id: uuid.UUID, table_name: str) -> str:
    payload = {
        "created_at": created_at.isoformat(),
        "id": str(item_id),
        "table": table_name,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_next_token(
    token: str,
    table_name: str,
) -> tuple[datetime, uuid.UUID] | None:
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
    except ValueError, binascii.Error, UnicodeDecodeError:
        return None

    if not isinstance(data, dict) or set(data.keys()) != {"created_at", "id", "table"}:
        return None
    if data.get("table") != table_name:
        return None

    raw_created_at = data.get("created_at")
    raw_id = data.get("id")
    if not isinstance(raw_created_at, str) or not isinstance(raw_id, str):
        return None

    try:
        return datetime.fromisoformat(raw_created_at), uuid.UUID(raw_id)
    except ValueError:
        return None


def parse_list_params(
    event: dict[str, Any],
    table_name: str,
) -> tuple[int | None, tuple[datetime, uuid.UUID] | None, list[str]]:
    params = event.get("queryStringParameters")
    if not isinstance(params, dict):
        return DEFAULT_PAGE_SIZE, None, []

    errors: list[str] = []
    limit = DEFAULT_PAGE_SIZE

    raw_limit = params.get("limit")
    if raw_limit is not None:
        try:
            parsed_limit = int(raw_limit)
        except TypeError, ValueError:
            errors.append(f"limit must be an integer between 1 and {MAX_PAGE_SIZE}")
        else:
            if 1 <= parsed_limit <= MAX_PAGE_SIZE:
                limit = parsed_limit
            else:
                errors.append(f"limit must be an integer between 1 and {MAX_PAGE_SIZE}")

    cursor: tuple[datetime, uuid.UUID] | None = None
    raw_token = params.get("next_token")
    if raw_token is not None:
        if not isinstance(raw_token, str) or not raw_token:
            errors.append("Invalid next_token")
        else:
            cursor = decode_next_token(raw_token, table_name)
            if cursor is None:
                errors.append("Invalid next_token")

    if errors:
        return None, None, errors

    return limit, cursor, []


def _format_columns(columns: tuple[str, ...]) -> sql.Composed:
    return sql.SQL(", ").join(sql.Identifier(col) for col in columns)


def insert_item(
    table_name: str,
    columns: tuple[str, ...],
    data: dict[str, Any],
    entity_label: str,
    *,
    unique_error: str | None = None,
) -> dict[str, Any]:
    insert_cols = tuple(data.keys())
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in insert_cols)
    query = sql.SQL(
        "INSERT INTO {table} ({insert_cols}) VALUES ({placeholders}) "
        "RETURNING {return_cols}"
    ).format(
        table=sql.Identifier(table_name),
        insert_cols=_format_columns(insert_cols),
        placeholders=placeholders,
        return_cols=_format_columns(columns),
    )
    values = tuple(data[col] for col in insert_cols)

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, values)
            row = cur.fetchone()
    except pg_errors.UniqueViolation:
        return error_response(
            409,
            unique_error or f"{entity_label.capitalize()} already exists",
        )
    except psycopg.Error, ClientError, BotoCoreError:
        logger.exception("Failed to save %s", entity_label)
        return error_response(500, f"Failed to save {entity_label}")

    return json_response(201, row)


def list_items(
    event: dict[str, Any],
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
) -> dict[str, Any]:
    limit, cursor, errors = parse_list_params(event, table_name)
    if limit is None:
        return error_response(400, *errors)

    if cursor is None:
        query = sql.SQL(
            "SELECT {cols} FROM {table} ORDER BY created_at DESC, id DESC LIMIT %s"
        ).format(
            cols=_format_columns(columns),
            table=sql.Identifier(table_name),
        )
        params: tuple[Any, ...] = (limit + 1,)
    else:
        query = sql.SQL(
            "SELECT {cols} FROM {table} "
            "WHERE (created_at, id) < (%s, %s) "
            "ORDER BY created_at DESC, id DESC "
            "LIMIT %s"
        ).format(
            cols=_format_columns(columns),
            table=sql.Identifier(table_name),
        )
        params = (cursor[0], cursor[1], limit + 1)

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, params)
            rows = cur.fetchall()
    except psycopg.Error, ClientError, BotoCoreError:
        logger.exception("Failed to list %ss", entity_label)
        return error_response(500, f"Failed to list {entity_label}s")

    has_more = len(rows) > limit
    items = rows[:limit]
    body: dict[str, Any] = {"items": items, "count": len(items)}

    if has_more and items:
        last_item = items[-1]
        body["next_token"] = encode_next_token(
            last_item["created_at"],
            last_item["id"],
            table_name,
        )

    return json_response(200, body)


def get_item_by_id(
    event: dict[str, Any],
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
) -> dict[str, Any]:
    item_id, id_error = get_path_id(event, entity_label)
    if item_id is None:
        return error_response(400, id_error or f"Invalid {entity_label} id")

    query = sql.SQL("SELECT {cols} FROM {table} WHERE id = %s").format(
        cols=_format_columns(columns),
        table=sql.Identifier(table_name),
    )

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, (item_id,))
            item = cur.fetchone()
    except psycopg.Error, ClientError, BotoCoreError:
        logger.exception("Failed to get %s", entity_label)
        return error_response(500, f"Failed to get {entity_label}")

    if item is None:
        return error_response(404, f"{entity_label.capitalize()} not found")

    return json_response(200, item)


def update_item_by_id(
    event: dict[str, Any],
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
    validator: Callable[[dict[str, Any]], tuple[dict[str, Any] | None, list[str]]],
    *,
    unique_error: str | None = None,
) -> dict[str, Any]:
    item_id, id_error = get_path_id(event, entity_label)
    if item_id is None:
        return error_response(400, id_error or f"Invalid {entity_label} id")

    parsed, error = parse_json_body(event)
    if parsed is None:
        return error_response(400, error or "Invalid request body")

    updates, errors = validator(parsed)
    if updates is None:
        return error_response(400, *errors)

    assignments: list[sql.Composable] = [
        sql.SQL("{} = %s").format(sql.Identifier(field)) for field in updates
    ]
    assignments.append(sql.SQL("updated_at = NOW()"))
    query = sql.SQL(
        "UPDATE {table} SET {assignments} WHERE id = %s RETURNING {return_cols}"
    ).format(
        table=sql.Identifier(table_name),
        assignments=sql.SQL(", ").join(assignments),
        return_cols=_format_columns(columns),
    )
    values = (*updates.values(), item_id)

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, values)
            item = cur.fetchone()
    except pg_errors.UniqueViolation:
        return error_response(
            409,
            unique_error or f"{entity_label.capitalize()} already exists",
        )
    except psycopg.Error, ClientError, BotoCoreError:
        logger.exception("Failed to update %s", entity_label)
        return error_response(500, f"Failed to update {entity_label}")

    if item is None:
        return error_response(404, f"{entity_label.capitalize()} not found")

    return json_response(200, item)


def delete_item_by_id(
    event: dict[str, Any],
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
) -> dict[str, Any]:
    item_id, id_error = get_path_id(event, entity_label)
    if item_id is None:
        return error_response(400, id_error or f"Invalid {entity_label} id")

    query = sql.SQL("DELETE FROM {table} WHERE id = %s RETURNING {return_cols}").format(
        table=sql.Identifier(table_name),
        return_cols=_format_columns(columns),
    )

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, (item_id,))
            deleted = cur.fetchone()
    except psycopg.Error, ClientError, BotoCoreError:
        logger.exception("Failed to delete %s", entity_label)
        return error_response(500, f"Failed to delete {entity_label}")

    if deleted is None:
        return error_response(404, f"{entity_label.capitalize()} not found")

    return json_response(200, {"deleted": deleted})
