"""Centralized error model. Every error response has the shape:
{"error": {"code": "<machine_code>", "message": "<text>", "details": [...optional]}}
Machine codes are stable keys the frontend translates via i18n."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException
import logging

logger = logging.getLogger("virocare")


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, code: str | None = None, message: str | None = None, headers: dict | None = None):
        self.code = code or self.code
        self.message = message or self.code
        self.headers = headers
        super().__init__(self.message)


class BadRequest(AppError):
    status_code = 400


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"

    def __init__(self, code: str | None = None, message: str | None = None):
        super().__init__(code, message, headers={"WWW-Authenticate": "Bearer"})


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


def _body(code: str, message: str, details: list | None = None) -> dict:
    err: dict = {"code": code, "message": message}
    if details:
        err["details"] = details
    return {"error": err}


_HTTP_CODES = {401: "unauthorized", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 429: "rate_limited"}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(_body(exc.code, exc.message), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Deliberately omit the submitted "input" so passwords are never echoed back.
        details = [{
            "field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")),
            "code": e["type"],
            "message": e["msg"].removeprefix("Value error, "),
        } for e in exc.errors()]
        return JSONResponse(_body("validation_error", "Invalid request data", details), status_code=422)

    @app.exception_handler(RateLimitExceeded)
    async def rate_limited(_: Request, exc: RateLimitExceeded):
        return JSONResponse(_body("rate_limited", "Too many requests, try again later"),
                            status_code=429, headers={"Retry-After": "60"})

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        logger.exception("Unhandled error", exc_info=exc)  # logged server-side only
        return JSONResponse(_body("internal_error", "Internal server error"), status_code=500)
