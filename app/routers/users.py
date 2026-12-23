import uuid
from typing import Any

import db
from fastapi import APIRouter, Query, status
from schemas import (
    DeletedResponse,
    ErrorResponse,
    PaginatedResponse,
    UserCreate,
    UserResponse,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["users"])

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


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=UserResponse,
    responses={
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def create_user(payload: UserCreate) -> dict[str, Any]:
    return db.insert_item(
        TABLE_NAME,
        USER_COLUMNS,
        payload.model_dump(exclude_none=True),
        "user",
        unique_error="Email already exists",
    )


@router.get(
    "",
    response_model=PaginatedResponse[UserResponse],
    response_model_exclude_unset=True,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def list_users(
    limit: int = Query(default=db.DEFAULT_PAGE_SIZE, ge=1, le=db.MAX_PAGE_SIZE),
    next_token: str | None = Query(default=None),
) -> PaginatedResponse[UserResponse]:
    result = db.list_items(
        TABLE_NAME,
        USER_COLUMNS,
        "user",
        limit=limit,
        next_token=next_token,
    )
    items = [UserResponse.model_validate(item) for item in result["items"]]
    if "next_token" in result:
        return PaginatedResponse[UserResponse](
            items=items,
            count=result["count"],
            next_token=result["next_token"],
        )
    return PaginatedResponse[UserResponse](
        items=items,
        count=result["count"],
    )


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def get_user(user_id: uuid.UUID) -> dict[str, Any]:
    return db.get_item_by_id(TABLE_NAME, USER_COLUMNS, "user", user_id)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def update_user(user_id: uuid.UUID, payload: UserUpdate) -> dict[str, Any]:
    return db.update_item_by_id(
        TABLE_NAME,
        USER_COLUMNS,
        "user",
        user_id,
        payload.model_dump(exclude_unset=True),
        unique_error="Email already exists",
    )


@router.delete(
    "/{user_id}",
    response_model=DeletedResponse[UserResponse],
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def delete_user(user_id: uuid.UUID) -> dict[str, Any]:
    return db.delete_item_by_id(TABLE_NAME, USER_COLUMNS, "user", user_id)
