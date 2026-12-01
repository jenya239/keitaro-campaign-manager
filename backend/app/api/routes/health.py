from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_settings
from app.config import Settings

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    return {
        "status": "ok",
        "mode": settings.keitaro_mode,
        "keitaro": "fake"
        if settings.keitaro_mode == "fake"
        else ("configured" if settings.real_keitaro_configured else "not_configured"),
        "campaign_name_prefix": settings.campaign_name_prefix.strip(),
    }
