"""Demo-only controls. They answer 404 unless the process is in fake mode."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import get_settings
from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import OfferLinkWrite

router = APIRouter(tags=["demo"])


class FaultBody(BaseModel):
    method: str = Field(min_length=1, max_length=8)
    path_contains: str = Field(min_length=1, max_length=200)
    status_code: int = Field(default=500, ge=400, le=599)


def _unavailable() -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={
            "error": {
                "code": "not_found",
                "message": "Demo controls are only available in fake mode.",
                "details": {},
            }
        },
    )


def _fake(request: Request, settings: Settings) -> FakeKeitaroGateway | None:
    gateway = request.app.state.gateway
    fake_mode = settings.keitaro_mode.strip().lower() == "fake"
    if not fake_mode or not isinstance(gateway, FakeKeitaroGateway):
        return None
    return gateway


@router.post("/api/demo/faults")
def arm_fault(
    body: FaultBody,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    gateway = _fake(request, settings)
    if gateway is None:
        return _unavailable()
    gateway.arm_fault(
        method=body.method,
        path_contains=body.path_contains,
        status_code=body.status_code,
        times=1,
    )
    return JSONResponse(status_code=200, content={"armed": True})


@router.post("/api/demo/streams/{stream_id}/diverge")
def diverge_stream(
    stream_id: int,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    gateway = _fake(request, settings)
    if gateway is None:
        return _unavailable()
    if not gateway.has_stream(stream_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "not_found",
                    "message": "Stream was not found in the fake tracker.",
                    "details": {},
                }
            },
        )
    gateway.replace_offers_externally(
        stream_id,
        [OfferLinkWrite(offer_id=108, share=100, state="active")],
    )
    return JSONResponse(status_code=200, content={"diverged": True, "offer_id": 108})
