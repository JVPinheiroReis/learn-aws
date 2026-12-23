import math
import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    Field,
    StrictInt,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
NonEmptyStr = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
DescriptionStr = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


def _validate_email(value: Any) -> str:
    if (
        not isinstance(value, str)
        or len(cleaned := value.strip()) > 254
        or not EMAIL_REGEX.match(cleaned)
    ):
        raise ValueError("email must be a valid email address")
    return cleaned.lower()


def _validate_price(value: Any) -> Decimal:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, Decimal))
        or (isinstance(value, float) and not math.isfinite(value))
        or (isinstance(value, Decimal) and not value.is_finite())
    ):
        raise ValueError("price is required and must be a positive number")
    decimal_value = Decimal(str(value))
    if decimal_value <= 0:
        raise ValueError("price is required and must be a positive number")
    return decimal_value


def _check_non_empty_patch(model: BaseModel) -> BaseModel:
    if not model.model_fields_set:
        raise ValueError("At least one updatable field is required")
    for field in model.model_fields_set:
        if getattr(model, field) is None:
            raise ValueError(f"{field} cannot be null")
    return model


class UserCreate(BaseModel):
    name: NonEmptyStr
    email: str
    age: StrictInt | None = Field(default=None, ge=0)
    location: NonEmptyStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_field(cls, value: Any) -> str:
        return _validate_email(value)


class UserUpdate(BaseModel):
    name: NonEmptyStr | None = None
    email: str | None = None
    age: StrictInt | None = Field(default=None, ge=0)
    location: NonEmptyStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_field(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _validate_email(value)

    @model_validator(mode="after")
    def validate_patch(self) -> UserUpdate:
        _check_non_empty_patch(self)
        return self


class UserResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    age: int | None
    location: str | None
    created_at: datetime
    updated_at: datetime | None


class ProductCreate(BaseModel):
    name: NonEmptyStr
    price: Decimal
    description: DescriptionStr | None = None

    @field_validator("price", mode="before")
    @classmethod
    def validate_price_field(cls, value: Any) -> Decimal:
        return _validate_price(value)


class ProductUpdate(BaseModel):
    name: NonEmptyStr | None = None
    price: Decimal | None = None
    description: DescriptionStr | None = None

    @field_validator("price", mode="before")
    @classmethod
    def validate_price_field(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        return _validate_price(value)

    @model_validator(mode="after")
    def validate_patch(self) -> ProductUpdate:
        _check_non_empty_patch(self)
        return self


class ProductResponse(BaseModel):
    id: uuid.UUID
    name: str
    price: Decimal
    description: str | None
    created_at: datetime
    updated_at: datetime | None

    @field_serializer("price")
    def serialize_price(self, value: Decimal) -> int | float:
        return int(value) if value % 1 == 0 else float(value)


class PaginatedResponse[T](BaseModel):
    items: list[T]
    count: int
    next_token: str | None = None


class DeletedResponse[T](BaseModel):
    deleted: T


class ErrorResponse(BaseModel):
    errors: list[str]


class HealthResponse(BaseModel):
    status: str
    environment: str
