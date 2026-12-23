import os

from errors import ApiError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mangum import Mangum
from routers import products, users
from schemas import HealthResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

app = FastAPI(title="learn-aws")


def _format_validation_error(error: dict[str, object]) -> str:
    msg = str(error.get("msg", "Invalid request")).removeprefix("Value error, ")
    raw_loc = error.get("loc")
    if isinstance(raw_loc, (tuple, list)):
        parts = [str(part) for part in raw_loc]
        if parts and parts[0] in {"body", "query", "path"}:
            parts = parts[1:]
        if parts:
            return f"{'.'.join(parts)}: {msg}"
    return msg


@app.exception_handler(ApiError)
async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"errors": exc.errors})


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    messages = [_format_validation_error(err) for err in exc.errors()]
    return JSONResponse(status_code=422, content={"errors": messages})


@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(
    _request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"errors": [str(exc.detail)]},
    )


@app.get("/health", tags=["health"], response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        environment=os.environ.get("ENVIRONMENT", "local"),
    )


app.include_router(users.router)
app.include_router(products.router)

handler = Mangum(app, lifespan="off")
