import math
from decimal import Decimal
from typing import Any

from common import (
    delete_item_by_id,
    error_response,
    get_item_by_id,
    insert_item,
    list_items,
    parse_json_body,
    update_item_by_id,
)

TABLE_NAME = "products"
PRODUCT_COLUMNS = (
    "id",
    "name",
    "price",
    "description",
    "created_at",
    "updated_at",
)


def validate_product(
    payload: dict[str, Any],
    *,
    partial: bool = False,
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    data: dict[str, Any] = {}

    if not partial or "name" in payload:
        name = payload.get("name")
        if isinstance(name, str) and name.strip():
            data["name"] = name.strip()
        else:
            errors.append("name is required and must be a non-empty string")

    if not partial or "price" in payload:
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

    if "description" in payload:
        description = payload.get("description")
        if description is not None or partial:
            if isinstance(description, str) and description.strip():
                data["description"] = description.strip()
            else:
                errors.append("description must be a non-empty string")

    if partial and not data and not errors:
        errors.append("At least one updatable field is required")

    if errors:
        return None, errors

    return data, []


def create_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    parsed, error = parse_json_body(event)
    if parsed is None:
        return error_response(400, error or "Invalid request body")

    data, errors = validate_product(parsed)
    if data is None:
        return error_response(400, *errors)

    return insert_item(TABLE_NAME, PRODUCT_COLUMNS, data, "product")


def list_products(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return list_items(event, TABLE_NAME, PRODUCT_COLUMNS, "product")


def get_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return get_item_by_id(event, TABLE_NAME, PRODUCT_COLUMNS, "product")


def update_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return update_item_by_id(
        event,
        TABLE_NAME,
        PRODUCT_COLUMNS,
        "product",
        lambda payload: validate_product(payload, partial=True),
    )


def delete_product(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return delete_item_by_id(event, TABLE_NAME, PRODUCT_COLUMNS, "product")
