from collections.abc import Callable, Iterable, Mapping
from typing import cast

from fastapi import FastAPI, status
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ExceptionHandler

from app.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ServiceError,
    ValidationError,
)

type ExceptionMapping = Mapping[type[ServiceError], int]

# Defaults for the generic service errors. Starlette picks the handler of the closest class in the
# exception's MRO, so a route module can map a specific subclass to a different status code.
BASE_EXCEPTION_MAPPINGS: ExceptionMapping = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    ValidationError: status.HTTP_400_BAD_REQUEST,
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    PermissionDeniedError: status.HTTP_403_FORBIDDEN,
    ConflictError: status.HTTP_409_CONFLICT,
}


def create_error_handler(status_code: int) -> Callable[[Request, ServiceError], Response]:
    """Create an exception handler that returns a ServiceError as JSON.

    Args:
        status_code: The HTTP status code of the response.

    Returns:
        A handler that responds with {"detail": <error message>}. A 401 response also tells the client to
        send a Bearer token, as RFC 6750 asks.
    """
    headers = {"WWW-Authenticate": "Bearer"} if status_code == status.HTTP_401_UNAUTHORIZED else None

    def handler(_: Request, exc: ServiceError) -> Response:
        return JSONResponse(status_code=status_code, content={"detail": exc.message}, headers=headers)

    return handler


def register_exception_handlers(app: FastAPI, mappings: Iterable[ExceptionMapping]) -> None:
    """Register a JSON error handler for every mapped exception.

    Args:
        app: The FastAPI application.
        mappings: Exception-to-status-code mappings. Later mappings win for the same exception.
    """
    for mapping in mappings:
        for exc_class, status_code in mapping.items():
            app.add_exception_handler(exc_class, cast(ExceptionHandler, create_error_handler(status_code)))
