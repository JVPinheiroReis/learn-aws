import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from common import (
    delete_item_by_id,
    get_item_by_id,
    json_response,
    list_items,
    parse_json_body,
    put_item,
)

ENTITY_TYPE = "PRODUCT"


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


def create_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    parsed, error = parse_json_body(event)
    if parsed is None:
        return json_response(400, {"error": error})

    data, errors = validate_product(parsed)
    if data is None:
        return json_response(400, {"errors": errors})

    product = {
        "id": str(uuid.uuid4()),
        **data,
        "created_at": datetime.now(UTC).isoformat(),
        "type": ENTITY_TYPE,
    }
    return put_item(product, "product")


def list_products(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return list_items(ENTITY_TYPE, "product")


def get_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return get_item_by_id(event, ENTITY_TYPE, "product")


def delete_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return delete_item_by_id(event, ENTITY_TYPE, "product")
