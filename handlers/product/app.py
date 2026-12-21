import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("DynamoTable")


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    product = {
        "id": str(uuid.uuid4()),
        "name": "Test Product",
        "price": Decimal("99.90"),
        "description": "Test product description",
        "created_at": datetime.now(UTC).isoformat(),
        "type": "PRODUCT",
    }

    res = table.put_item(Item=product)

    return {
        "statusCode": 201,
        "body": json.dumps(res),
    }
