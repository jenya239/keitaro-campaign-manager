import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.present import campaign_list, campaign_view, operation_view
from app.api.schemas import CreateCampaignBody
from app.integrations.keitaro.protocol import KeitaroGateway
from app.services.create_campaign import CreateCampaignService, CreateCommand, CreateResult
from app.services.errors import ServiceError

router = APIRouter(tags=["campaigns"])


def get_sessions(request: Request) -> sessionmaker[Session]:
    sessions = request.app.state.sessions
    if not isinstance(sessions, sessionmaker):
        raise RuntimeError("database sessions are not configured")
    return sessions


def get_gateway(request: Request) -> KeitaroGateway:
    return cast(KeitaroGateway, request.app.state.gateway)


def get_create_service(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    gateway: Annotated[KeitaroGateway, Depends(get_gateway)],
) -> CreateCampaignService:
    return CreateCampaignService(sessions, gateway)


@router.get("/api/campaigns")
def list_campaigns(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> list[dict[str, object]]:
    return campaign_list(sessions)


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
    return body
