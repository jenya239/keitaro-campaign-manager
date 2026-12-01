"""VR-01..VR-13 through the API and the fake tracker.

Offer ids 101–105 stand in for the recorded letters A–E. Push here is a real
PUT. After that PUT, a removed offer is `removed_synced`, so bringing it back
is `pending_restore`. The pure replay file copies the draft instead, and
therefore sees `synced` for that one step. The shares are the same.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import OfferLinkWrite
from app.main import create_app

pytestmark = pytest.mark.usefixtures("engine")


@pytest.fixture
def api(database_url: str, engine: Engine) -> Iterator[tuple[TestClient, FakeKeitaroGateway]]:
    application = create_app(
        Settings(
            database_url=database_url,
            keitaro_mode="fake",
            keitaro_api_key="",
            seed_demo=False,
        )
    )
    gateway = FakeKeitaroGateway()
    application.state.gateway = gateway
    with TestClient(application) as client:
        yield client, gateway
    application.state.engine.dispose()
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE offer_links, stream_mirrors, sync_operations, "
                "campaign_mirrors RESTART IDENTITY CASCADE"
            )
        )


def test_recorded_patterns_round_trip_through_the_api(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert opened.status_code == 200
    campaign = opened.json()
    assert _screen(campaign) == [
        (103, 34, False, "active"),
        (101, 33, False, "active"),
        (102, 33, False, "active"),
    ]
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "offers", body={"offer_id": 104})
    assert _shares(campaign) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _row(campaign, 104)["sync_state"] == "pending_add"
    assert _landings(campaign)["dirty"] is True

    campaign = _mutate(client, campaign, "push")
    assert _shares(campaign) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "offers", body={"offer_id": 105})
    assert _shares(campaign) == {101: 20, 102: 20, 103: 20, 104: 20, 105: 20}
    assert _landings(campaign)["dirty"] is True

    campaign = _mutate(client, campaign, "cancel")
    assert _shares(campaign) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert 105 not in _shares(campaign)
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "links", offer_id=102, action="remove")
    assert _screen(campaign) == [
        (104, 34, False, "active"),
        (101, 33, False, "active"),
        (103, 33, False, "active"),
        (102, 0, False, "removed"),
    ]
    assert _row(campaign, 102)["sync_state"] == "removed_local"
    assert _landings(campaign)["dirty"] is True

    campaign = _mutate(client, campaign, "push")
    assert _row(campaign, 102)["status"] == "removed"
    assert _row(campaign, 102)["sync_state"] == "removed_synced"
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "links", offer_id=102, action="bring-back")
    assert _shares(campaign) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _row(campaign, 102)["sync_state"] == "pending_restore"
    assert _landings(campaign)["dirty"] is True

    campaign = _mutate(client, campaign, "push")
    assert _shares(campaign) == {101: 25, 102: 25, 103: 25, 104: 25}
    assert _row(campaign, 102)["sync_state"] == "synced"
    assert _landings(campaign)["dirty"] is False

    gateway.replace_offers_externally(
        8102,
        [
            OfferLinkWrite(offer_id=102, share=25, state="active"),
            OfferLinkWrite(offer_id=104, share=25, state="active"),
        ],
    )
    fetched = client.post(f"/api/campaigns/{campaign['id']}/fetch")
    assert fetched.status_code == 200
    campaign = fetched.json()
    assert _screen(campaign) == [
        (102, 25, False, "active"),
        (104, 25, False, "active"),
        (101, 0, False, "removed"),
        (103, 0, False, "removed"),
    ]
    assert _row(campaign, 101)["sync_state"] == "removed_remote"
    assert _row(campaign, 103)["sync_state"] == "removed_remote"
    assert sum(_shares(campaign).values()) == 50
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "links", offer_id=102, action="pin")
    assert _row(campaign, 102)["pinned"] is True
    assert _landings(campaign)["dirty"] is False

    campaign = _mutate(client, campaign, "links", offer_id=101, action="bring-back")
    assert _screen(campaign) == [
        (101, 38, False, "active"),
        (104, 37, False, "active"),
        (102, 25, True, "active"),
        (103, 0, False, "removed"),
    ]
    assert _row(campaign, 101)["sync_state"] == "pending_restore"
    assert _landings(campaign)["dirty"] is True

    campaign = _mutate(client, campaign, "push")
    assert _screen(campaign) == [
        (101, 38, False, "active"),
        (104, 37, False, "active"),
        (102, 25, True, "active"),
        (103, 0, False, "removed"),
    ]
    assert _row(campaign, 102)["pinned"] is True
    assert _landings(campaign)["dirty"] is False


def _mutate(
    client: TestClient,
    campaign: dict[str, object],
    kind: str,
    *,
    offer_id: int | None = None,
    action: str = "",
    body: dict[str, int] | None = None,
) -> dict[str, object]:
    stream_id = _landings(campaign)["id"]
    if kind == "offers":
        path = f"/api/streams/{stream_id}/offers"
    elif kind == "push":
        path = f"/api/streams/{stream_id}/push"
    elif kind == "cancel":
        path = f"/api/streams/{stream_id}/cancel"
    else:
        link_id = _row(campaign, offer_id or 0)["id"]
        path = f"/api/streams/{stream_id}/links/{link_id}/{action}"
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return payload


def _landings(campaign: dict[str, object]) -> dict[str, object]:
    streams = campaign["streams"]
    assert isinstance(streams, list)
    for stream in streams:
        assert isinstance(stream, dict)
        if stream["schema"] == "landings":
            return stream
    raise AssertionError("no landing stream")


def _rows(campaign: dict[str, object]) -> list[dict[str, object]]:
    links = _landings(campaign)["links"]
    assert isinstance(links, list)
    return [row for row in links if isinstance(row, dict)]


def _row(campaign: dict[str, object], offer_id: int) -> dict[str, object]:
    return next(row for row in _rows(campaign) if int(row["offer_id"]) == offer_id)


def _shares(campaign: dict[str, object]) -> dict[int, int]:
    return {int(row["offer_id"]): int(row["share"]) for row in _rows(campaign)}


def _screen(campaign: dict[str, object]) -> list[tuple[int, int, bool, str]]:
    ordered = sorted(
        _rows(campaign),
        key=lambda row: (
            0 if row["status"] == "active" else 1,
            -int(row["share"]),
            int(row["creation_order"]),
            int(row["offer_id"]),
        ),
    )
    return [
        (int(row["offer_id"]), int(row["share"]), bool(row["pinned"]), str(row["status"]))
        for row in ordered
    ]
