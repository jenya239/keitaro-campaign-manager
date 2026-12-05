import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.campaigns import router as campaigns_router
from app.api.routes.campaigns import service_error_body
from app.api.routes.demo import router as demo_router
from app.api.routes.health import router as health_router
from app.api.routes.streams import router as streams_router
from app.config import Settings, check_real_prefix, load_settings
from app.db import make_engine, make_session_factory
from app.integrations.keitaro.errors import KeitaroError
from app.integrations.keitaro.factory import build_gateway
from app.logging_config import configure_logging
from app.services.errors import ServiceError
from app.services.reconcile import ReconcileService

logger = logging.getLogger("app.startup")


def create_app(settings: Settings | None = None) -> FastAPI:
    current = settings or load_settings()
    check_real_prefix(current)
    configure_logging(current.log_level)
    mode = current.keitaro_mode.strip().lower()
    logger.info(
        "mode=%s key_present=%s prefix=%s",
        mode,
        "yes" if current.keitaro_api_key.strip() else "no",
        current.campaign_name_prefix.strip() or "(none)",
    )
    app = FastAPI(title="Keitaro campaign manager", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=current.cors_origin_list,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )
    app.state.settings = current
    app.state.gateway = build_gateway(current)
    engine = make_engine(current.database_url)
    app.state.engine = engine
    app.state.sessions = make_session_factory(engine)

    @app.exception_handler(ServiceError)
    def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        sessions = request.app.state.sessions
        return JSONResponse(status_code=exc.status_code, content=service_error_body(sessions, exc))

    @app.exception_handler(KeitaroError)
    def handle_keitaro_error(_request: Request, exc: KeitaroError) -> JSONResponse:
        status = exc.status_code or 502
        return JSONResponse(
            status_code=status,
            content={"error": {"code": exc.code, "message": str(exc), "details": {}}},
        )

    app.include_router(health_router)
    app.include_router(campaigns_router)
    app.include_router(streams_router)
    app.include_router(demo_router)
    if current.seed_demo and current.keitaro_mode.strip().lower() == "fake":
        ReconcileService(app.state.sessions, app.state.gateway).open_existing(510)
    return app


app = create_app()
