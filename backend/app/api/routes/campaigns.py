import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_settings
from app.api.present import campaign_list, campaign_view, operation_view
from app.api.schemas import CreateCampaignBody, OpenCampaignBody
from app.config import Settings
from app.integrations.keitaro.protocol import KeitaroGateway
from app.services.create_campaign import CreateCampaignService, CreateCommand, CreateResult
from app.services.errors import ServiceError
from app.services.reconcile import ReconcileService

router = APIRouter(tags=["campaigns"])


def get_sessions(request: Request) -> sessionmaker[Session]:
    sessions = request.app.state.sessions
    if not isinstance(sessions, sessionmaker):
        raise RuntimeError("database sessions are not configured")
    return sessions


def get_gateway(request: Request) -> KeitaroGateway:
    return cast(KeitaroGateway, request.app.state.gateway)


def _protected_prefix(settings: Settings) -> str:
    if settings.keitaro_mode.strip().lower() == "real":
        return settings.campaign_name_prefix.strip()
    return ""


def get_reconcile_service(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    gateway: Annotated[KeitaroGateway, Depends(get_gateway)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReconcileService:
    return ReconcileService(sessions, gateway, protected_prefix=_protected_prefix(settings))


def get_create_service(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    gateway: Annotated[KeitaroGateway, Depends(get_gateway)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CreateCampaignService:
    return CreateCampaignService(
        sessions,
        gateway,
        name_prefix=settings.campaign_name_prefix,
    )


@router.get("/api/campaigns")
def list_campaigns(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> list[dict[str, object]]:
    return campaign_list(sessions)


@router.post("/api/campaigns/open")
def open_campaign(
    body: OpenCampaignBody,
    service: Annotated[ReconcileService, Depends(get_reconcile_service)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    campaign_id = service.open_existing(body.keitaro_campaign_id)
    campaign = campaign_view(sessions, campaign_id)
    if campaign is None:
        return _error("not_found", "Campaign was not found.", 404)
    return JSONResponse(status_code=200, content=campaign)


@router.post("/api/campaigns/{campaign_id}/fetch")
def fetch_campaign(
    campaign_id: uuid.UUID,
    service: Annotated[ReconcileService, Depends(get_reconcile_service)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    service.fetch(campaign_id)
    campaign = campaign_view(sessions, campaign_id)
    if campaign is None:
        return _error("not_found", "Campaign was not found.", 404)
    return JSONResponse(status_code=200, content=campaign)


@router.get("/api/campaigns/{campaign_id}")
def get_campaign(
    campaign_id: uuid.UUID,
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    campaign = campaign_view(sessions, campaign_id)
    if campaign is None:
        return _error("not_found", "Campaign was not found.", 404)
    return JSONResponse(status_code=200, content=campaign)


@router.post("/api/campaigns")
def create_campaign(
    body: CreateCampaignBody,
    service: Annotated[CreateCampaignService, Depends(get_create_service)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JSONResponse:
    result = service.start(
        CreateCommand(
            name=body.name,
            geo=body.geo,
            offer_id=body.offer_id,
            domain_id=body.domain_id,
            group_id=body.group_id,
            traffic_source_id=body.traffic_source_id,
            idempotency_key=idempotency_key or body.idempotency_key,
        )
    )
    return _created(sessions, result)


@router.get("/api/operations/{operation_id}")
def get_operation(
    operation_id: uuid.UUID,
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    view = operation_view(sessions, operation_id)
    if view is None:
        return _error("not_found", "Operation was not found.", 404)
    return JSONResponse(status_code=200, content=view)


@router.post("/api/operations/{operation_id}/resume")
def resume_operation(
    operation_id: uuid.UUID,
    service: Annotated[CreateCampaignService, Depends(get_create_service)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    result = service.resume(operation_id)
    return _created(sessions, result)


def _created(sessions: sessionmaker[Session], result: CreateResult) -> JSONResponse:
    view = operation_view(sessions, result.operation_id)
    if view is None:
        return _error("not_found", "Operation was not found.", 404)
    return JSONResponse(status_code=result.http_status, content=view)


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": {}}},
    )


def service_error_body(sessions: sessionmaker[Session], error: ServiceError) -> dict[str, object]:
    body: dict[str, object] = {
        "error": {"code": error.code, "message": error.message, "details": error.details}
    }
    operation_id = error.details.get("operation_id")
    if isinstance(operation_id, str):
        view = operation_view(sessions, uuid.UUID(operation_id))
        if view is not None:
            body["operation"] = view["operation"]
            body["campaign"] = view["campaign"]
    campaign_id = error.details.get("campaign_id")
    if isinstance(campaign_id, str) and "campaign" not in body:
        body["campaign"] = campaign_view(sessions, uuid.UUID(campaign_id))
    return body
