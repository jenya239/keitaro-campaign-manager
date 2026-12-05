"""JSON shapes for campaigns and create operations."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.domain.dirty import is_dirty
from app.persistence.orm import CampaignMirror, OfferLink, StreamMirror, SyncOperation


def operation_view(
    sessions: sessionmaker[Session], operation_id: uuid.UUID
) -> dict[str, object] | None:
    with sessions() as session:
        operation = session.get(SyncOperation, operation_id)
        if operation is None:
            return None
        campaign = None
        if operation.campaign_id is not None:
            campaign = _load_campaign(session, operation.campaign_id)
        return {
            "operation": _operation_payload(operation),
            "campaign": None if campaign is None else campaign_payload(campaign),
            "error": _error_payload(operation),
        }


def campaign_view(
    sessions: sessionmaker[Session], campaign_id: uuid.UUID
) -> dict[str, object] | None:
    with sessions() as session:
        campaign = _load_campaign(session, campaign_id)
        if campaign is None:
            return None
        return campaign_payload(campaign)


def campaign_list(sessions: sessionmaker[Session]) -> list[dict[str, object]]:
    with sessions() as session:
        rows = session.scalars(
            select(CampaignMirror)
            .options(selectinload(CampaignMirror.streams).selectinload(StreamMirror.links))
            .order_by(CampaignMirror.created_at)
        ).all()
        return [campaign_payload(row) for row in rows]


def campaign_payload(campaign: CampaignMirror) -> dict[str, object]:
    return {
        "id": str(campaign.id),
        "name": campaign.name,
        "geo": campaign.geo,
        "seed_offer_id": campaign.seed_offer_id,
        "keitaro_campaign_id": campaign.keitaro_campaign_id,
        "domain_id": campaign.domain_id,
        "domain_binding_confirmed": campaign.domain_binding_confirmed,
        "group_id": campaign.group_id,
        "traffic_source_id": campaign.traffic_source_id,
        "alias": campaign.alias,
        "status": campaign.status,
        "streams": [stream_payload(stream) for stream in campaign.streams],
    }


def stream_payload(stream: StreamMirror) -> dict[str, object]:
    return {
        "id": str(stream.id),
        "keitaro_stream_id": stream.keitaro_stream_id,
        "name": stream.name,
        "position": stream.position,
        "stream_type": stream.stream_type,
        "schema": stream.schema_name,
        "action_type": stream.action_type,
        "action_payload": stream.action_payload,
        "role": stream.role,
        "filters": stream.filters,
        "dirty": _dirty(stream),
        "links": [link_payload(link) for link in stream.links],
    }


def link_payload(link: OfferLink) -> dict[str, object]:
    return {
        "id": str(link.id),
        "offer_id": link.offer_id,
        "name": link.offer_name,
        "share": link.share,
        "pinned": link.pinned,
        "status": link.status,
        "sync_state": link.sync_state,
        "creation_order": link.creation_order,
        "keitaro_link_id": link.keitaro_link_id,
    }


def _load_campaign(session: Session, campaign_id: uuid.UUID) -> CampaignMirror | None:
    return session.scalar(
        select(CampaignMirror)
        .where(CampaignMirror.id == campaign_id)
        .options(selectinload(CampaignMirror.streams).selectinload(StreamMirror.links))
    )


def _operation_payload(operation: SyncOperation) -> dict[str, object]:
    steps: list[dict[str, object]] = []
    for step in operation.steps:
        steps.append(
            {
                "name": step.get("name"),
                "status": step.get("status"),
                "error": step.get("error"),
            }
        )
    unverifiable = _unverifiable(operation)
    return {
        "id": str(operation.id),
        "kind": operation.kind,
        "status": operation.status,
        "steps": steps,
        "error": operation.error,
        "unverifiable": unverifiable,
    }


def _unverifiable(operation: SyncOperation) -> list[str]:
    for step in operation.steps:
        result = step.get("result")
        if step.get("name") == "verify" and isinstance(result, dict):
            raw = result.get("unverifiable")
            if isinstance(raw, list) and all(isinstance(item, str) for item in raw):
                return list(raw)
    return []


def _error_payload(operation: SyncOperation) -> dict[str, object] | None:
    if operation.status == "succeeded":
        return None
    failed = next((step for step in operation.steps if step.get("status") == "failed"), None)
    code = "failed"
    if failed is not None and isinstance(failed.get("error_code"), str):
        code = str(failed["error_code"])
    return {
        "code": code,
        "message": operation.error or "The operation did not finish.",
        "details": {"operation_id": str(operation.id)},
    }


def _dirty(stream: StreamMirror) -> bool:
    live = [(link.offer_id, link.share, link.status) for link in stream.links]
    snapshot: list[tuple[int, int, str]] = []
    for item in stream.snapshot:
        offer_id = item.get("offer_id")
        share = item.get("share")
        status = item.get("status")
        if isinstance(offer_id, int) and isinstance(share, int) and isinstance(status, str):
            snapshot.append((offer_id, share, status))
    return is_dirty(live, snapshot)
