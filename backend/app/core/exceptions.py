"""Centralized application exceptions and FastAPI error handlers."""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


class PayTrackError(Exception):
    """Base domain exception for PayTrack."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "paytrack_error",
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class AuthenticationError(PayTrackError):
    def __init__(self, message: str = "Invalid authentication credentials") -> None:
        super().__init__(message, status.HTTP_401_UNAUTHORIZED, "authentication_error")


class AuthorizationError(PayTrackError):
    def __init__(self, message: str = "Insufficient permissions") -> None:
        super().__init__(message, status.HTTP_403_FORBIDDEN, "authorization_error")


class NotFoundError(PayTrackError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(message, status.HTTP_404_NOT_FOUND, "not_found")


class ConflictError(PayTrackError):
    def __init__(self, message: str = "Resource conflict or duplicate record") -> None:
        super().__init__(message, status.HTTP_409_CONFLICT, "conflict")


class ValidationError(PayTrackError):
    def __init__(self, message: str = "Validation error") -> None:
        super().__init__(message, status.HTTP_422_UNPROCESSABLE_ENTITY, "validation_error")


class RateLimitError(PayTrackError):
    def __init__(self, message: str = "Too many requests. Please try again later.") -> None:
        super().__init__(message, status.HTTP_429_TOO_MANY_REQUESTS, "rate_limit_exceeded")


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI app."""

    @app.exception_handler(PayTrackError)
    async def paytrack_error_handler(request: Request, exc: PayTrackError) -> JSONResponse:
        logger.warning(
            "domain_error",
            code=exc.code,
            status_code=exc.status_code,
            path=request.url.path,
            detail=exc.message,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "request_validation_error",
                    "message": "Invalid request payload",
                    "details": exc.errors(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_exception", path=request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected internal error occurred.",
                }
            },
        )
