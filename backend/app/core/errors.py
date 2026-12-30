from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import get_request_id


class ErrorDetail(BaseModel):
    code: str
    kind: str
    requestId: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class AppError(Exception):
    """Base domain/application error mapped to the MedNearby-compatible envelope."""

    def __init__(self, code: str, kind: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.kind = kind
        self.status_code = status_code


def build_error_response(code: str, kind: str, status_code: int) -> JSONResponse:
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            kind=kind,
            requestId=get_request_id(),
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(),
        headers={"Cache-Control": "no-store"},
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        response = build_error_response(exc.code, exc.kind, exc.status_code)
        if exc.code=="RESOURCE_BUSY" or exc.status_code==429:
            response.headers["Retry-After"]="60" if exc.status_code==429 else "1"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return build_error_response("NOT_FOUND", "not_found", 404)
        if exc.status_code == 405:
            return build_error_response("METHOD_NOT_ALLOWED", "validation", 405)
        return build_error_response("HTTP_ERROR", "error", exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return build_error_response("VALIDATION_ERROR", "validation", 422)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return build_error_response("INTERNAL_ERROR", "server", 500)
