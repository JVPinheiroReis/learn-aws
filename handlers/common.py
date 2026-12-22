import base64
import binascii
import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_table: Any = None


def get_table() -> Any:
    global _table
    if _table is None:
        table_name = os.environ.get("TABLE_NAME", "DynamoTable")
        _table = boto3.resource("dynamodb").Table(table_name)
    return _table


def get_type_index_name() -> str:
    return os.environ.get("TYPE_INDEX_NAME", "TypeIndex")


def json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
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


def get_path_id(event: dict[str, Any]) -> str | None:
    path_params = event.get("pathParameters")
    if not isinstance(path_params, dict):
        return None
    item_id = path_params.get("id")
    if not isinstance(item_id, str) or not item_id.strip():
        return None
    return item_id.strip()


def encode_next_token(last_key: dict[str, Any]) -> str:
    raw = json.dumps(last_key, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_next_token(token: str, entity_type: str) -> dict[str, str] | None:
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
    except ValueError, binascii.Error, UnicodeDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    item_id = data.get("id")
    item_type = data.get("type")
    if (
        not isinstance(item_id, str)
        or not item_id
        or item_type != entity_type
        or set(data.keys()) != {"id", "type"}
    ):
        return None

    return {"id": item_id, "type": item_type}


def parse_list_params(
    event: dict[str, Any],
    entity_type: str,
) -> tuple[int | None, dict[str, str] | None, list[str]]:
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

    start_key: dict[str, str] | None = None
    raw_token = params.get("next_token")
    if raw_token is not None:
        if not isinstance(raw_token, str) or not raw_token:
            errors.append("Invalid next_token")
        else:
            start_key = decode_next_token(raw_token, entity_type)
            if start_key is None:
                errors.append("Invalid next_token")

    if errors:
        return None, None, errors

    return limit, start_key, []


def put_item(item: dict[str, Any], entity_label: str) -> dict[str, Any]:
    try:
        get_table().put_item(Item=item)
    except ClientError, BotoCoreError:
        logger.exception("Failed to save %s", entity_label)
        return error_response(500, f"Failed to save {entity_label}")

    return json_response(201, item)


def list_items(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
) -> dict[str, Any]:
    limit, start_key, errors = parse_list_params(event, entity_type)
    if limit is None:
        return error_response(400, *errors)

    query_kwargs: dict[str, Any] = {
        "IndexName": get_type_index_name(),
        "KeyConditionExpression": Key("type").eq(entity_type),
        "Limit": limit,
    }
    if start_key is not None:
        query_kwargs["ExclusiveStartKey"] = start_key

    try:
        response = get_table().query(**query_kwargs)
    except ClientError, BotoCoreError:
        logger.exception("Failed to list %ss", entity_label)
        return error_response(500, f"Failed to list {entity_label}s")

    items = response.get("Items", [])
    body: dict[str, Any] = {"items": items, "count": len(items)}

    last_key = response.get("LastEvaluatedKey")
    if isinstance(last_key, dict):
        body["next_token"] = encode_next_token(last_key)

    return json_response(200, body)


def get_item_by_id(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
) -> dict[str, Any]:
    item_id = get_path_id(event)
    if item_id is None:
        return error_response(400, f"{entity_label.capitalize()} id is required")

    try:
        response = get_table().get_item(Key={"id": item_id, "type": entity_type})
    except ClientError, BotoCoreError:
        logger.exception("Failed to get %s", entity_label)
        return error_response(500, f"Failed to get {entity_label}")

    item = response.get("Item")
    if not item:
        return error_response(404, f"{entity_label.capitalize()} not found")

    return json_response(200, item)


def update_item_by_id(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
    validator: Callable[[dict[str, Any]], tuple[dict[str, Any] | None, list[str]]],
) -> dict[str, Any]:
    item_id = get_path_id(event)
    if item_id is None:
        return error_response(400, f"{entity_label.capitalize()} id is required")

    parsed, error = parse_json_body(event)
    if parsed is None:
        return error_response(400, error or "Invalid request body")

    updates, errors = validator(parsed)
    if updates is None:
        return error_response(400, *errors)

    updates["updated_at"] = datetime.now(UTC).isoformat()

    names: dict[str, str] = {"#id": "id", "#type": "type"}
    values: dict[str, Any] = {}
    assignments: list[str] = []
    for index, (field, value) in enumerate(updates.items()):
        name_key = f"#f{index}"
        value_key = f":v{index}"
        names[name_key] = field
        values[value_key] = value
        assignments.append(f"{name_key} = {value_key}")

    try:
        response = get_table().update_item(
            Key={"id": item_id, "type": entity_type},
            UpdateExpression=f"SET {', '.join(assignments)}",
            ConditionExpression="attribute_exists(#id) AND attribute_exists(#type)",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if (
            exc.response.get("Error", {}).get("Code")
            == "ConditionalCheckFailedException"
        ):
            return error_response(404, f"{entity_label.capitalize()} not found")
        logger.exception("Failed to update %s", entity_label)
        return error_response(500, f"Failed to update {entity_label}")
    except BotoCoreError:
        logger.exception("Failed to update %s", entity_label)
        return error_response(500, f"Failed to update {entity_label}")

    return json_response(200, response["Attributes"])


def delete_item_by_id(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
) -> dict[str, Any]:
    item_id = get_path_id(event)
    if item_id is None:
        return error_response(400, f"{entity_label.capitalize()} id is required")

    try:
        response = get_table().delete_item(
            Key={"id": item_id, "type": entity_type},
            ReturnValues="ALL_OLD",
        )
    except ClientError, BotoCoreError:
        logger.exception("Failed to delete %s", entity_label)
        return error_response(500, f"Failed to delete {entity_label}")

    deleted = response.get("Attributes")
    if not deleted:
        return error_response(404, f"{entity_label.capitalize()} not found")

    return json_response(200, {"deleted": deleted})
