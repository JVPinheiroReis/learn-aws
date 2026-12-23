import base64
import binascii
import json
import logging
import os
import uuid
from datetime import datetime
from typing import Any

import boto3
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from errors import ApiError
from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.rows import dict_row

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
DEFAULT_DATABASE_URL_PARAM = "/learn-aws/dev/database-url"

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
    except pg_errors.UniqueViolation as exc:
        raise ApiError(
            409,
            [unique_error or f"{entity_label.capitalize()} already exists"],
        ) from exc
    except (psycopg.Error, ClientError, BotoCoreError) as exc:
        logger.exception("Failed to save %s", entity_label)
        raise ApiError(500, [f"Failed to save {entity_label}"]) from exc

    if row is None:
        raise ApiError(500, [f"Failed to save {entity_label}"])

    return row


def list_items(
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
    *,
    limit: int = DEFAULT_PAGE_SIZE,
    next_token: str | None = None,
) -> dict[str, Any]:
    cursor: tuple[datetime, uuid.UUID] | None = None
    if next_token is not None:
        if not next_token:
            raise ApiError(400, ["Invalid next_token"])
        cursor = decode_next_token(next_token, table_name)
        if cursor is None:
            raise ApiError(400, ["Invalid next_token"])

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
    except (psycopg.Error, ClientError, BotoCoreError) as exc:
        logger.exception("Failed to list %ss", entity_label)
        raise ApiError(500, [f"Failed to list {entity_label}s"]) from exc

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

    return body


def get_item_by_id(
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
    item_id: uuid.UUID,
) -> dict[str, Any]:
    query = sql.SQL("SELECT {cols} FROM {table} WHERE id = %s").format(
        cols=_format_columns(columns),
        table=sql.Identifier(table_name),
    )

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, (item_id,))
            item = cur.fetchone()
    except (psycopg.Error, ClientError, BotoCoreError) as exc:
        logger.exception("Failed to get %s", entity_label)
        raise ApiError(500, [f"Failed to get {entity_label}"]) from exc

    if item is None:
        raise ApiError(404, [f"{entity_label.capitalize()} not found"])

    return item


def update_item_by_id(
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
    item_id: uuid.UUID,
    updates: dict[str, Any],
    *,
    unique_error: str | None = None,
) -> dict[str, Any]:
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
    except pg_errors.UniqueViolation as exc:
        raise ApiError(
            409,
            [unique_error or f"{entity_label.capitalize()} already exists"],
        ) from exc
    except (psycopg.Error, ClientError, BotoCoreError) as exc:
        logger.exception("Failed to update %s", entity_label)
        raise ApiError(500, [f"Failed to update {entity_label}"]) from exc

    if item is None:
        raise ApiError(404, [f"{entity_label.capitalize()} not found"])

    return item


def delete_item_by_id(
    table_name: str,
    columns: tuple[str, ...],
    entity_label: str,
    item_id: uuid.UUID,
) -> dict[str, Any]:
    query = sql.SQL("DELETE FROM {table} WHERE id = %s RETURNING {return_cols}").format(
        table=sql.Identifier(table_name),
        return_cols=_format_columns(columns),
    )

    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(query, (item_id,))
            deleted = cur.fetchone()
    except (psycopg.Error, ClientError, BotoCoreError) as exc:
        logger.exception("Failed to delete %s", entity_label)
        raise ApiError(500, [f"Failed to delete {entity_label}"]) from exc

    if deleted is None:
        raise ApiError(404, [f"{entity_label.capitalize()} not found"])

    return {"deleted": deleted}
