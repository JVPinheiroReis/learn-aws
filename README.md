# learn-aws

Serverless REST API built with AWS SAM, Python 3.15 Lambda functions, API Gateway, and Neon Postgres.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
- Python 3.15
- [Neon CLI](https://neon.com/docs/cli/install.md)

## Setup

```sh
uv sync
```

`boto3` and `pytest` live in the `dev` dependency group because the AWS Lambda Python runtime already includes `boto3`. `psycopg[binary]` is a runtime dependency exported to `handlers/requirements.txt`:

```sh
uv export --no-hashes --no-dev -o handlers/requirements.txt
```

## Database (Neon Postgres)

- `sql/001_schema.sql` defines `users` and `products` (applied to both `prod` and `dev`).
- `sql/002_seed.sql` inserts sample data for practice on `dev`.
- Practice SQL interactively on `dev`:

```sh
neon psql dev
```

- Deployed Lambdas read the pooled `DATABASE_URL` from AWS SSM Parameter Store (`SecureString`, tier `Standard`, free) at `/learn-aws/dev/database-url` (Neon `dev`) or `/learn-aws/prod/database-url` (Neon `prod`).
- For local runs, set `DATABASE_URL` in the environment to override SSM.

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

`sam deploy` (and `--config-env dev`) deploys stack `learn-aws-dev` with `Environment=dev`, 7-day log retention, and `/learn-aws/dev/database-url`. `--config-env prod` deploys stack `learn-aws-prod` with `Environment=prod`, 30-day log retention, and `/learn-aws/prod/database-url`.

After deployment, the stack outputs include `ApiUrl` and `DatabaseUrlParam`.

## Endpoints

- `POST /users` — Create a user (`name`, `email`; optional `age`, `location`; returns `409` on duplicate email)
- `GET /users` — List users (keyset pagination with `limit` 1–100 and `next_token`)
- `GET /users/{id}` — Get a user by UUID
- `PATCH /users/{id}` — Partially update a user
- `DELETE /users/{id}` — Delete a user
- `POST /products` — Create a product (`name`, `price`; optional `description`)
- `GET /products` — List products (keyset pagination with `limit` 1–100 and `next_token`)
- `GET /products/{id}` — Get a product by UUID
- `PATCH /products/{id}` — Partially update a product
- `DELETE /products/{id}` — Delete a product

All error responses return JSON in the form `{"errors": ["..."]}`.
