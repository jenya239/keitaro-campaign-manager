from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.health import router as health_router
from app.config import Settings, load_settings
from app.integrations.keitaro.factory import build_gateway
from app.logging_config import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    current = settings or load_settings()
    configure_logging(current.log_level)
    app = FastAPI(title="Keitaro campaign manager", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=current.cors_origin_list,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )
    app.state.settings = current
    app.state.gateway = build_gateway(current)
    app.include_router(health_router)
    return app


app = create_app()
