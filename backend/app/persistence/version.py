"""Optimistic version on the local campaign mirror."""

import uuid
from typing import cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.persistence.orm import CampaignMirror
from app.services.errors import ServiceError


def bump_version(session: Session, campaign_id: uuid.UUID, expected: int) -> None:
    result = cast(
        CursorResult[tuple[object, ...]],
        session.execute(
            update(CampaignMirror)
            .where(CampaignMirror.id == campaign_id, CampaignMirror.version == expected)
            .values(version=expected + 1)
        ),
    )
    if result.rowcount != 1:
        raise ServiceError(
            "stale",
            "The campaign changed. Reload it and try again.",
            409,
            details={"campaign_id": str(campaign_id)},
        )
    campaign = session.get(CampaignMirror, campaign_id)
    if campaign is not None:
        session.expire(campaign, ["version"])
