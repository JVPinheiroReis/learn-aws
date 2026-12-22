# learn-aws

Serverless REST API built with AWS SAM, Python 3.15 Lambda functions, API Gateway, and DynamoDB.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
- Python 3.15

## Setup

```sh
uv sync
```

`boto3` and `pytest` live in the `dev` dependency group because the AWS Lambda Python runtime already includes `boto3`. If you add runtime dependencies to `[project.dependencies]` in `pyproject.toml`, regenerate `handlers/requirements.txt` before building:

```sh
uv export --no-hashes --no-dev -o handlers/requirements.txt
```

## Checks & Tests

```sh
uv run pytest
ruff check .
ruff format --check .
ty check
sam validate --template template.yaml --lint
```

## Build & Deploy

```sh
sam build
sam deploy
```

After deployment, the stack outputs include `ApiUrl`, `TableName`, and `TableArn`.

## Endpoints

- `POST /users` — Create a user (`name`, `email`; optional `age`, `location`)
- `GET /users` — List users (supports `limit` 1–100 and `next_token`)
- `GET /users/{id}` — Get a user by ID
- `PATCH /users/{id}` — Partially update a user
- `DELETE /users/{id}` — Delete a user
- `POST /products` — Create a product (`name`, `price`; optional `description`)
- `GET /products` — List products (supports `limit` 1–100 and `next_token`)
- `GET /products/{id}` — Get a product by ID
- `PATCH /products/{id}` — Partially update a product
- `DELETE /products/{id}` — Delete a product

All error responses return JSON in the form `{"errors": ["..."]}`.
