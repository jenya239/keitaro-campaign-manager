import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_settings
from app.api.present import campaign_view
from app.api.routes.campaigns import _protected_prefix, get_gateway, get_sessions
from app.api.schemas import AddOfferBody
from app.config import Settings
from app.integrations.keitaro.protocol import KeitaroGateway
from app.services.editor import EditorService
from app.services.publish import PublishService

router = APIRouter(tags=["streams"])


def get_publish(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    gateway: Annotated[KeitaroGateway, Depends(get_gateway)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PublishService:
    return PublishService(sessions, gateway, protected_prefix=_protected_prefix(settings))


def get_editor(
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
    gateway: Annotated[KeitaroGateway, Depends(get_gateway)],
) -> EditorService:
    return EditorService(sessions, gateway)


@router.get("/api/offers")
def search_offers(
    editor: Annotated[EditorService, Depends(get_editor)],
    q: Annotated[str, Query()] = "",
    stream_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[dict[str, object]]:
    return editor.search(q, stream_id)


@router.post("/api/streams/{stream_id}/offers")
def add_offer(
    stream_id: uuid.UUID,
    body: AddOfferBody,
    editor: Annotated[EditorService, Depends(get_editor)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, editor.add(stream_id, body.offer_id))


@router.post("/api/streams/{stream_id}/links/{link_id}/remove")
def remove_offer(
    stream_id: uuid.UUID,
    link_id: uuid.UUID,
    editor: Annotated[EditorService, Depends(get_editor)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, editor.remove(stream_id, link_id))


@router.post("/api/streams/{stream_id}/links/{link_id}/bring-back")
def bring_back(
    stream_id: uuid.UUID,
    link_id: uuid.UUID,
    editor: Annotated[EditorService, Depends(get_editor)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, editor.restore(stream_id, link_id))


@router.post("/api/streams/{stream_id}/links/{link_id}/pin")
def pin_offer(
    stream_id: uuid.UUID,
    link_id: uuid.UUID,
    editor: Annotated[EditorService, Depends(get_editor)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, editor.pin_link(stream_id, link_id))


@router.post("/api/streams/{stream_id}/links/{link_id}/unpin")
def unpin_offer(
    stream_id: uuid.UUID,
    link_id: uuid.UUID,
    editor: Annotated[EditorService, Depends(get_editor)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, editor.unpin_link(stream_id, link_id))


@router.post("/api/streams/{stream_id}/push")
def push_stream(
    stream_id: uuid.UUID,
    publish: Annotated[PublishService, Depends(get_publish)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, publish.push(stream_id))


@router.post("/api/streams/{stream_id}/cancel")
def cancel_stream(
    stream_id: uuid.UUID,
    publish: Annotated[PublishService, Depends(get_publish)],
    sessions: Annotated[sessionmaker[Session], Depends(get_sessions)],
) -> JSONResponse:
    return _campaign(sessions, publish.cancel(stream_id))


def _campaign(sessions: sessionmaker[Session], campaign_id: uuid.UUID) -> JSONResponse:
    campaign = campaign_view(sessions, campaign_id)
    if campaign is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": {"code": "not_found", "message": "Campaign was not found.", "details": {}}
            },
        )
    return JSONResponse(status_code=200, content=campaign)
