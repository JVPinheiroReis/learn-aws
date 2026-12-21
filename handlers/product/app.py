import json
import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("DynamoTable")


def json_response(status_code: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def validate_product(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    data: dict[str, Any] = {}

    name = payload.get("name")
    if isinstance(name, str) and name.strip():
        data["name"] = name.strip()
    else:
        errors.append("name is required and must be a non-empty string")

    price = payload.get("price")
    if (
        not isinstance(price, bool)
        and isinstance(price, (int, float))
        and math.isfinite(price)
        and price > 0
    ):
        data["price"] = Decimal(str(price))
    else:
        errors.append("price is required and must be a positive number")

    description = payload.get("description")
    if description is not None:
        if isinstance(description, str) and description.strip():
            data["description"] = description.strip()
        else:
            errors.append("description must be a non-empty string")

    if errors:
        return None, errors

    return data, []


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    raw_body = event.get("body")
    if not raw_body:
        return json_response(400, {"error": "Request body is required"})

    try:
        parsed = json.loads(raw_body)
    except (TypeError, json.JSONDecodeError):
        return json_response(400, {"error": "Invalid JSON body"})

    if not isinstance(parsed, dict):
        return json_response(400, {"error": "Request body must be a JSON object"})

    data, errors = validate_product(parsed)
    if data is None:
        return json_response(400, {"errors": errors})

    product = {
        "id": str(uuid.uuid4()),
        **data,
        "created_at": datetime.now(UTC).isoformat(),
        "type": "PRODUCT",
    }

    try:
        table.put_item(Item=product)
    except (ClientError, BotoCoreError) as exc:
        print(f"Failed to save product: {exc}")
        return json_response(500, {"error": "Failed to save product"})

    response_body = {**product, "price": float(product["price"])}
    return json_response(201, response_body)
