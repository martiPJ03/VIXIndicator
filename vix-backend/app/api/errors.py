"""Turns every failure into the error envelope (API_CONTRACT.md section 6)."""

import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.schemas import ErrorDetail, ErrorEnvelope

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Raise from a route to answer with a specific status and error code."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


# Errors raised by the framework itself, before any route runs.
_HTTP_ERRORS = {
    404: ("not_found", "Not found."),
    405: ("method_not_allowed", "Method not allowed."),
}


def error_response(
    status_code: int,
    code: str,
    message: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=status_code,
        headers={**(headers or {}), "Cache-Control": "no-store"},
    )


async def _handle_api_error(request: Request, error: ApiError) -> JSONResponse:
    return error_response(error.status_code, error.code, error.message)


async def _handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
    code, message = _HTTP_ERRORS.get(error.status_code, ("http_error", str(error.detail)))
    # Keeps headers such as "Allow" on a 405.
    return error_response(error.status_code, code, message, error.headers)


async def _handle_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # A location looks like ("query", "range"); the last part is the name.
    names = sorted({str(detail["loc"][-1]) for detail in error.errors()})
    return error_response(
        422, "invalid_parameter", f"Invalid or missing parameter: {', '.join(names)}."
    )


async def _handle_database_error(request: Request, error: OperationalError) -> JSONResponse:
    logger.error("Database unavailable on %s", request.url.path, exc_info=error)
    return error_response(503, "database_unavailable", "The database is unavailable.")


async def _handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    # The server logs the traceback; none of it is sent to the client.
    return error_response(500, "internal_error", "Something went wrong.")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(HTTPException, _handle_http_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(OperationalError, _handle_database_error)
    app.add_exception_handler(Exception, _handle_unexpected_error)
