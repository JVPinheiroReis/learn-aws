# learn-aws

My sandbox serverless REST API built with FastAPI, Mangum, AWS SAM, Python 3.15 Lambda, API Gateway HTTP API, and Neon Postgres.

## Stack & Requirements

- [uv](https://docs.astral.sh/uv/)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
- Python 3.15
- [Neon CLI](https://neon.com/docs/cli/install.md)

## Setup & Dependencies

```sh
uv sync
```

I keep `boto3`, `pytest`, `httpx`, and `uvicorn` in the `dev` group since the AWS Lambda Python runtime already ships with `boto3`. Runtime dependencies (`fastapi`, `mangum`, `psycopg[binary]`) get exported to `app/requirements.txt` for SAM:

```sh
uv export --no-hashes --no-dev -o app/requirements.txt
```

## Database Notes (Neon Postgres)

- Schema lives in `sql/001_schema.sql` (`users` and `products`), applied to both `prod` and `dev`.
- Sample data lives in `sql/002_seed.sql` (loaded on `dev` only).
- Quick SQL shell on `dev`:

```sh
neon psql dev
```

- Non-interactive commands need `--` before `psql` flags:

```sh
neon psql dev -- -f sql/001_schema.sql
neon psql dev -- -f sql/002_seed.sql
neon psql dev -- -c "TRUNCATE TABLE users, products;"
```

- On AWS, Lambdas pull the pooled `DATABASE_URL` from SSM Parameter Store (`SecureString`, tier `Standard`, free):
  - `/learn-aws/dev/database-url` (Neon `dev`)
  - `/learn-aws/prod/database-url` (Neon `prod`)
- Locally, `DATABASE_URL` in the environment overrides SSM.

## Local Run

```sh
uv run --env-file .env.local uvicorn main:app --app-dir app --reload
```

Swagger UI: `http://127.0.0.1:8000/docs`.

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
sam deploy --config-env prod
```

- `sam deploy` (or `--config-env dev`) targets stack `learn-aws-dev` (`Environment=dev`, 7-day log retention, `/learn-aws/dev/database-url`).
- `--config-env prod` targets stack `learn-aws-prod` (`Environment=prod`, 30-day log retention, `/learn-aws/prod/database-url`).
- Stack outputs: `ApiUrl` and `DatabaseUrlParam`.

## Endpoints

- `GET /health` — health check with active `environment`
- `POST /users` — `name`, `email`; optional `age`, `location` (`409` on duplicate email)
- `GET /users` — keyset pagination via `limit` (1–100) and `next_token`
- `GET /users/{user_id}` — fetch by UUID
- `PATCH /users/{user_id}` — partial update
- `DELETE /users/{user_id}` — delete by UUID
- `POST /products` — `name`, `price`; optional `description`
- `GET /products` — keyset pagination via `limit` (1–100) and `next_token`
- `GET /products/{product_id}` — fetch by UUID
- `PATCH /products/{product_id}` — partial update
- `DELETE /products/{product_id}` — delete by UUID

Errors always come back as `{"errors": ["..."]}`.
