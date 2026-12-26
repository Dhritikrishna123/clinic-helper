from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.errors import build_error_response, register_exception_handlers
from app.core.request_context import generate_request_id, get_request_id, set_request_id
from app.core.settings import get_settings
from app.infrastructure.database import check_db_connection
from app.modules.identity.provisioning_routes import router as provisioning_router
from app.modules.identity.routes import router as identity_router
from app.modules.identity.security import MAX_JSON_PAYLOAD_BYTES
from app.modules.patients.routes import router as patients_router
from app.modules.practitioners.routes import router as practitioners_router
from app.modules.scheduling.routes import router as scheduling_router


class HealthResponse(BaseModel):
    status: str


def create_app() -> FastAPI:
    settings = get_settings()
    # Disable interactive docs in production (S06).
    docs_url = None if settings.is_production else "/docs"
    redoc_url = None if settings.is_production else "/redoc"
    openapi_url = None if settings.is_production else "/openapi.json"

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
    )

    register_exception_handlers(app)
    app.include_router(identity_router)
    app.include_router(provisioning_router)
    app.include_router(practitioners_router)
    app.include_router(scheduling_router)
    app.include_router(patients_router)

    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-Id") or generate_request_id()
        set_request_id(req_id)
        if request.method in ("POST", "PUT", "PATCH"):
            raw_len = request.headers.get("Content-Length")
            if raw_len is not None:
                try:
                    if int(raw_len) > MAX_JSON_PAYLOAD_BYTES:
                        resp = build_error_response("PAYLOAD_TOO_LARGE", "validation", 413)
                        resp.headers["X-Request-Id"] = get_request_id()
                        return resp
                except ValueError:
                    resp = build_error_response("VALIDATION_ERROR", "validation", 422)
                    resp.headers["X-Request-Id"] = get_request_id()
                    return resp
        response = await call_next(request)
        response.headers["X-Request-Id"] = get_request_id()
        return response

    @app.get("/health/live", response_model=HealthResponse, tags=["health"])
    async def health_live() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get(
        "/health/ready",
        response_model=HealthResponse,
        responses={503: {"description": "Database unavailable"}},
        tags=["health"],
    )
    async def health_ready() -> Response:
        if not check_db_connection():
            return build_error_response("SERVICE_UNAVAILABLE", "unavailable", 503)
        return JSONResponse(
            status_code=200,
            content=HealthResponse(status="ready").model_dump(),
            headers={"Cache-Control": "no-store"},
        )

    return app


app = create_app()
