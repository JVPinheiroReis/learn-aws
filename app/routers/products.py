import uuid
from typing import Any

import db
from fastapi import APIRouter, Query, status
from schemas import (
    DeletedResponse,
    ErrorResponse,
    PaginatedResponse,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
)

router = APIRouter(prefix="/products", tags=["products"])

TABLE_NAME = "products"
PRODUCT_COLUMNS = (
    "id",
    "name",
    "price",
    "description",
    "created_at",
    "updated_at",
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ProductResponse,
    responses={
        422: {"model": ErrorResponse},
    },
)
def create_product(payload: ProductCreate) -> dict[str, Any]:
    return db.insert_item(
        TABLE_NAME,
        PRODUCT_COLUMNS,
        payload.model_dump(exclude_none=True),
        "product",
    )


@router.get(
    "",
    response_model=PaginatedResponse[ProductResponse],
    response_model_exclude_unset=True,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def list_products(
    limit: int = Query(default=db.DEFAULT_PAGE_SIZE, ge=1, le=db.MAX_PAGE_SIZE),
    next_token: str | None = Query(default=None),
) -> PaginatedResponse[ProductResponse]:
    result = db.list_items(
        TABLE_NAME,
        PRODUCT_COLUMNS,
        "product",
        limit=limit,
        next_token=next_token,
    )
    items = [ProductResponse.model_validate(item) for item in result["items"]]
    if "next_token" in result:
        return PaginatedResponse[ProductResponse](
            items=items,
            count=result["count"],
            next_token=result["next_token"],
        )
    return PaginatedResponse[ProductResponse](
        items=items,
        count=result["count"],
    )


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def get_product(product_id: uuid.UUID) -> dict[str, Any]:
    return db.get_item_by_id(TABLE_NAME, PRODUCT_COLUMNS, "product", product_id)


@router.patch(
    "/{product_id}",
    response_model=ProductResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def update_product(product_id: uuid.UUID, payload: ProductUpdate) -> dict[str, Any]:
    return db.update_item_by_id(
        TABLE_NAME,
        PRODUCT_COLUMNS,
        "product",
        product_id,
        payload.model_dump(exclude_unset=True),
    )


@router.delete(
    "/{product_id}",
    response_model=DeletedResponse[ProductResponse],
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def delete_product(product_id: uuid.UUID) -> dict[str, Any]:
    return db.delete_item_by_id(TABLE_NAME, PRODUCT_COLUMNS, "product", product_id)
