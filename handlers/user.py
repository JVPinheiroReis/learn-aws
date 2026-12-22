import re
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

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
TABLE_NAME = "users"
USER_COLUMNS = (
    "id",
    "name",
    "email",
    "age",
    "location",
    "created_at",
    "updated_at",
)


def validate_user(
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

    if not partial or "email" in payload:
        email = payload.get("email")
        if isinstance(email, str) and EMAIL_REGEX.match(email.strip()):
            data["email"] = email.strip().lower()
        else:
            errors.append("email is required and must be a valid email address")

    if "age" in payload:
        age = payload.get("age")
        if age is not None or partial:
            if not isinstance(age, bool) and isinstance(age, int) and age >= 0:
                data["age"] = age
            else:
                errors.append("age must be a non-negative integer")

    if "location" in payload:
        location = payload.get("location")
        if location is not None or partial:
            if isinstance(location, str) and location.strip():
                data["location"] = location.strip()
            else:
                errors.append("location must be a non-empty string")

    if partial and not data and not errors:
        errors.append("At least one updatable field is required")

    if errors:
        return None, errors

    return data, []


def create_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    parsed, error = parse_json_body(event)
    if parsed is None:
        return error_response(400, error or "Invalid request body")

    data, errors = validate_user(parsed)
    if data is None:
        return error_response(400, *errors)

    return insert_item(
        TABLE_NAME,
        USER_COLUMNS,
        data,
        "user",
        unique_error="Email already exists",
    )


def list_users(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return list_items(event, TABLE_NAME, USER_COLUMNS, "user")


def get_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return get_item_by_id(event, TABLE_NAME, USER_COLUMNS, "user")


def update_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return update_item_by_id(
        event,
        TABLE_NAME,
        USER_COLUMNS,
        "user",
        lambda payload: validate_user(payload, partial=True),
        unique_error="Email already exists",
    )


def delete_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return delete_item_by_id(event, TABLE_NAME, USER_COLUMNS, "user")
