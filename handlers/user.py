import re
import uuid
from datetime import UTC, datetime
from typing import Any

from common import (
    delete_item_by_id,
    get_item_by_id,
    json_response,
    list_items,
    parse_json_body,
    put_item,
)

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ENTITY_TYPE = "USER"


def validate_user(
    payload: dict[str, Any],
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    data: dict[str, Any] = {}

    name = payload.get("name")
    if isinstance(name, str) and name.strip():
        data["name"] = name.strip()
    else:
        errors.append("name is required and must be a non-empty string")

    email = payload.get("email")
    if isinstance(email, str) and EMAIL_REGEX.match(email.strip()):
        data["email"] = email.strip().lower()
    else:
        errors.append("email is required and must be a valid email address")

    age = payload.get("age")
    if age is not None:
        if not isinstance(age, bool) and isinstance(age, int) and age >= 0:
            data["age"] = age
        else:
            errors.append("age must be a non-negative integer")

    location = payload.get("location")
    if location is not None:
        if isinstance(location, str) and location.strip():
            data["location"] = location.strip()
        else:
            errors.append("location must be a non-empty string")

    if errors:
        return None, errors

    return data, []


def create_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    parsed, error = parse_json_body(event)
    if parsed is None:
        return json_response(400, {"error": error})

    data, errors = validate_user(parsed)
    if data is None:
        return json_response(400, {"errors": errors})

    user = {
        "id": str(uuid.uuid4()),
        **data,
        "created_at": datetime.now(UTC).isoformat(),
        "type": ENTITY_TYPE,
    }
    return put_item(user, "user")


def list_users(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return list_items(ENTITY_TYPE, "user")


def get_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return get_item_by_id(event, ENTITY_TYPE, "user")


def delete_user(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return delete_item_by_id(event, ENTITY_TYPE, "user")
