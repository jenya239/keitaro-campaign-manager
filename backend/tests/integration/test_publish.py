"""Push and cancel. The tracker is the fake, not a live Keitaro. ED-11..ED-13."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import OfferLinkWrite, RemoteOfferLink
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


def _open(client: TestClient) -> dict[str, object]:
    response = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    return body


def _landings(campaign: dict[str, object]) -> dict[str, object]:
    streams = campaign["streams"]
    assert isinstance(streams, list)
    stream = streams[1]
    assert isinstance(stream, dict)
    return stream


def _links(campaign: dict[str, object]) -> dict[int, dict[str, object]]:
    rows = _landings(campaign)["links"]
    assert isinstance(rows, list)
    return {int(row["offer_id"]): row for row in rows}


def _puts(gateway: FakeKeitaroGateway) -> int:
    return sum(
        1 for method, path in gateway.calls if method == "PUT" and path.startswith("/streams")
    )


def test_clean_push_does_not_call_the_tracker(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    before = list(gateway.calls)
    pushed = client.post(f"/api/streams/{_landings(opened)['id']}/push")
    assert pushed.status_code == 200
    assert _landings(pushed.json())["dirty"] is False
    assert gateway.calls == before


def test_push_body_clears_dirty_and_second_push_is_a_noop(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104}).json()
    removed = client.post(f"/api/streams/{stream_id}/links/{_links(added)[102]['id']}/remove")
    assert removed.status_code == 200
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 200
    assert _landings(pushed.json())["dirty"] is False
    links = _links(pushed.json())
    assert links[102]["status"] == "removed"
    assert links[102]["sync_state"] == "removed_synced"
    assert links[102]["keitaro_link_id"] is None
    assert links[104]["sync_state"] == "synced"
    assert links[101]["keitaro_link_id"] == 70001
    assert links[103]["keitaro_link_id"] == 70003
    assert links[104]["keitaro_link_id"] != 70001
    remote = {item.offer_id: item for item in gateway.get_stream(8102).offers}
    assert set(remote) == {101, 103, 104}
    assert (remote[101].share, remote[103].share, remote[104].share) == (33, 33, 34)
    puts = _puts(gateway)
    again = client.post(f"/api/streams/{stream_id}/push")
    assert again.status_code == 200
    assert _puts(gateway) == puts


def test_push_echoes_a_disabled_link(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    gateway._streams[8102].offers = [
        RemoteOfferLink(id=70001, stream_id=8102, offer_id=101, state="active", share=33),
        RemoteOfferLink(id=70002, stream_id=8102, offer_id=102, state="disabled", share=10),
        RemoteOfferLink(id=70003, stream_id=8102, offer_id=103, state="active", share=34),
    ]
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch").json()
    stream_id = _landings(fetched)["id"]
    client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 200
    remote = {item.offer_id: item for item in gateway.get_stream(8102).offers}
    assert remote[102].id == 70002
    assert remote[102].state == "disabled"
    assert remote[102].share == 10
    assert 104 in remote


def test_push_conflict_does_not_put(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    gateway.replace_offers_externally(
        8102,
        [
            OfferLinkWrite(offer_id=101, share=50, state="active"),
            OfferLinkWrite(offer_id=102, share=50, state="active"),
        ],
    )
    puts = _puts(gateway)
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 409
    assert pushed.json()["error"]["code"] == "remote_conflict"
    details = pushed.json()["error"]["details"]
    assert details["base"][0]["offer_id"] == 101
    assert {item["offer_id"] for item in details["remote"]} == {101, 102}
    assert 104 in {item["offer_id"] for item in details["local"]}
    assert _puts(gateway) == puts
    current = client.get(f"/api/campaigns/{opened['id']}").json()
    assert _landings(current)["dirty"] is True
    assert 104 in _links(current)


def test_push_timeout_keeps_dirty(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    gateway.arm_fault(method="PUT", path_contains="/streams/8102", status_code=500)
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 502
    assert pushed.json()["error"]["code"] == "keitaro_unavailable"
    current = client.get(f"/api/campaigns/{opened['id']}").json()
    assert _landings(current)["dirty"] is True
    assert [item.offer_id for item in gateway.get_stream(8102).offers] == [101, 102, 103]


def test_push_retry_adopts_matching_remote(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104}).json()
    gateway.replace_offers_externally(
        8102,
        [
            OfferLinkWrite(offer_id=offer_id, share=int(row["share"]), state="active")
            for offer_id, row in sorted(_links(added).items())
        ],
    )
    puts = _puts(gateway)
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 200
    assert _puts(gateway) == puts
    assert _landings(pushed.json())["dirty"] is False
    assert _links(pushed.json())[104]["sync_state"] == "synced"
    remote = {item.offer_id: item for item in gateway.get_stream(8102).offers}
    assert _links(pushed.json())[104]["keitaro_link_id"] == remote[104].id


def _diverge_read_back(
    gateway: FakeKeitaroGateway, offers: list[OfferLinkWrite]
) -> None:
    original = gateway.update_stream_offers

    def wrapped(stream_id: int, body: list[OfferLinkWrite]) -> object:
        written = original(stream_id, body)
        gateway.replace_offers_externally(stream_id, offers)
        return written

    gateway.update_stream_offers = wrapped  # type: ignore[method-assign]


@pytest.mark.parametrize(
    ("offers", "case"),
    [
        (
            [
                OfferLinkWrite(offer_id=101, share=33, state="active"),
                OfferLinkWrite(offer_id=103, share=33, state="active"),
                OfferLinkWrite(offer_id=104, share=34, state="active"),
                OfferLinkWrite(offer_id=108, share=0, state="active"),
            ],
            "extra",
        ),
        (
            [
                OfferLinkWrite(offer_id=101, share=50, state="active"),
                OfferLinkWrite(offer_id=103, share=50, state="active"),
            ],
            "missing",
        ),
        (
            [
                OfferLinkWrite(offer_id=101, share=50, state="active"),
                OfferLinkWrite(offer_id=103, share=25, state="active"),
                OfferLinkWrite(offer_id=104, share=25, state="active"),
            ],
            "changed",
        ),
    ],
)
def test_push_read_back_mismatch_keeps_the_draft(
    api: tuple[TestClient, FakeKeitaroGateway],
    offers: list[OfferLinkWrite],
    case: str,
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = str(_landings(opened)["id"])
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    assert added.status_code == 200
    removed = client.post(
        f"/api/streams/{stream_id}/links/{_links(added.json())[102]['id']}/remove"
    )
    assert removed.status_code == 200
    _diverge_read_back(gateway, offers)
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 409, case
    assert pushed.json()["error"]["code"] == "push_not_confirmed"
    current = client.get(f"/api/campaigns/{opened['id']}").json()
    assert _landings(current)["dirty"] is True
    assert _links(current)[104]["sync_state"] == "pending_add"


def test_push_rejects_an_empty_offer_set(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream = _landings(opened)
    for link in list(stream["links"]):
        removed = client.post(f"/api/streams/{stream['id']}/links/{link['id']}/remove")
        assert removed.status_code == 200
        stream = _landings(removed.json())
    before = len(gateway.calls)
    pushed = client.post(f"/api/streams/{stream['id']}/push")
    assert pushed.status_code == 422
    assert pushed.json()["error"]["code"] == "invalid_shares"
    assert "empty" in pushed.json()["error"]["message"]
    assert len(gateway.calls) == before


def test_push_rejects_active_shares_that_do_not_sum_to_100(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = str(_landings(opened)["id"])
    with engine.begin() as connection:
        connection.execute(text("UPDATE offer_links SET share = 10"))
    before = len(gateway.calls)
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 422
    assert pushed.json()["error"]["code"] == "invalid_shares"
    assert len(gateway.calls) == before
    assert _landings(client.get(f"/api/campaigns/{opened['id']}").json())["dirty"] is True


def test_push_allows_a_pinned_zero_share_when_active_shares_sum_to_100(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = str(_landings(opened)["id"])
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE offer_links SET share = 0, pinned = true WHERE offer_id = 101;
                UPDATE offer_links SET share = 50 WHERE offer_id = 102;
                UPDATE offer_links SET share = 50 WHERE offer_id = 103;
                """
            )
        )
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 200
    assert _links(pushed.json())[101]["share"] == 0
    assert _links(pushed.json())[101]["pinned"] is True
    remote = gateway.get_stream(8102)
    assert {(item.offer_id, item.share) for item in remote.offers} == {
        (101, 0),
        (102, 50),
        (103, 50),
    }


def test_cancel_restores_snapshot_without_remote_read(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104}).json()
    pushed = client.post(f"/api/streams/{stream_id}/push").json()
    assert _landings(pushed)["dirty"] is False
    with_e = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 105}).json()
    assert {row["share"] for row in _links(with_e).values()} == {20}
    cancelled = client.post(f"/api/streams/{stream_id}/cancel")
    assert cancelled.status_code == 200
    assert 105 not in _links(cancelled.json())
    assert {row["share"] for row in _links(cancelled.json()).values()} == {25}
    assert _landings(cancelled.json())["dirty"] is False
    gateway.replace_offers_externally(
        8102,
        [OfferLinkWrite(offer_id=101, share=9, state="active")],
    )
    before = list(gateway.calls)
    again = client.post(f"/api/streams/{stream_id}/cancel")
    assert again.status_code == 200
    assert gateway.calls == before
    assert {row["share"] for row in _links(again.json()).values()} == {25}
    assert [item.offer_id for item in gateway.get_stream(8102).offers] == [101]
    assert added["id"] == opened["id"]
