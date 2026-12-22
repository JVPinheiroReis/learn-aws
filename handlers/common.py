import json
import os
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError

TABLE_NAME = os.environ.get("TABLE_NAME", "DynamoTable")

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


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


def parse_json_body(event: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    raw_body = event.get("body")
    if not raw_body:
        return None, "Request body is required"

    try:
        parsed = json.loads(raw_body)
    except (TypeError, json.JSONDecodeError):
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


def put_item(item: dict[str, Any], entity_label: str) -> dict[str, Any]:
    try:
        table.put_item(Item=item)
    except (ClientError, BotoCoreError) as exc:
        print(f"Failed to save {entity_label}: {exc}")
        return json_response(500, {"error": f"Failed to save {entity_label}"})

    return json_response(201, item)


def list_items(entity_type: str, entity_label: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {
        "FilterExpression": Attr("type").eq(entity_type),
    }

    try:
        while True:
            response = table.scan(**scan_kwargs)
            items.extend(response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key
    except (ClientError, BotoCoreError) as exc:
        print(f"Failed to list {entity_label}s: {exc}")
        return json_response(500, {"error": f"Failed to list {entity_label}s"})

    return json_response(200, {"items": items, "count": len(items)})


def get_item_by_id(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
) -> dict[str, Any]:
    item_id = get_path_id(event)
    if item_id is None:
        return json_response(400, {"error": f"{entity_label.capitalize()} id is required"})

    try:
        response = table.get_item(Key={"id": item_id, "type": entity_type})
    except (ClientError, BotoCoreError) as exc:
        print(f"Failed to get {entity_label}: {exc}")
        return json_response(500, {"error": f"Failed to get {entity_label}"})

    item = response.get("Item")
    if not item:
        return json_response(404, {"error": f"{entity_label.capitalize()} not found"})

    return json_response(200, item)


def delete_item_by_id(
    event: dict[str, Any],
    entity_type: str,
    entity_label: str,
) -> dict[str, Any]:
    item_id = get_path_id(event)
    if item_id is None:
        return json_response(400, {"error": f"{entity_label.capitalize()} id is required"})

    try:
        response = table.delete_item(
            Key={"id": item_id, "type": entity_type},
            ReturnValues="ALL_OLD",
        )
    except (ClientError, BotoCoreError) as exc:
        print(f"Failed to delete {entity_label}: {exc}")
        return json_response(500, {"error": f"Failed to delete {entity_label}"})

    deleted = response.get("Attributes")
    if not deleted:
        return json_response(404, {"error": f"{entity_label.capitalize()} not found"})

    return json_response(200, {"deleted": deleted})
