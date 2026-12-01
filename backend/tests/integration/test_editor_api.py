"""Staged edits stay local until a later push. ED-05..ED-08, ED-14."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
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


def _exact(gateway: FakeKeitaroGateway, method: str, path: str) -> int:
    return sum(1 for call in gateway.calls if call == (method, path))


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


def test_add_is_local_and_splits_like_the_recording(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    before = gateway.call_count("PUT", "/")
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    assert added.status_code == 200
    campaign = added.json()
    assert _landings(campaign)["dirty"] is True
    assert {offer_id: row["share"] for offer_id, row in _links(campaign).items()} == {
        101: 25,
        102: 25,
        103: 25,
        104: 25,
    }
    assert _links(campaign)[104]["sync_state"] == "pending_add"
    assert _links(campaign)[104]["name"].startswith("104 ")
    assert gateway.call_count("PUT", "/") == before
    assert gateway.call_count("POST", "/streams") == 0
    remote = gateway.get_stream(8102)
    assert [item.offer_id for item in remote.offers] == [101, 102, 103]


def test_duplicate_add_does_not_redistribute_again(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, _gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    assert added.status_code == 200
    again = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "duplicate_offer"
    assert _links(again.json()["campaign"])[101]["share"] == 25


def test_remove_pending_add_restores_the_snapshot(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, _gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104}).json()
    link_id = _links(added)[104]["id"]
    removed = client.post(f"/api/streams/{stream_id}/links/{link_id}/remove")
    assert removed.status_code == 200
    campaign = removed.json()
    assert _landings(campaign)["dirty"] is False
    assert set(_links(campaign)) == {101, 102, 103}
    assert [row["share"] for row in _links(campaign).values()] == [33, 33, 34]


def test_remove_redistributes_and_bring_back_restores_quarters(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104}).json()
    removed = client.post(
        f"/api/streams/{stream_id}/links/{_links(added)[102]['id']}/remove"
    ).json()
    assert _links(removed)[102]["status"] == "removed"
    assert _links(removed)[102]["share"] == 0
    assert _links(removed)[102]["sync_state"] == "removed_local"
    assert {
        offer_id: row["share"] for offer_id, row in _links(removed).items() if offer_id != 102
    } == {101: 33, 103: 33, 104: 34}
    again = client.post(f"/api/streams/{stream_id}/links/{_links(removed)[102]['id']}/remove")
    assert again.status_code == 200
    assert _links(again.json())[104]["share"] == 34
    restored = client.post(
        f"/api/streams/{stream_id}/links/{_links(removed)[102]['id']}/bring-back"
    )
    assert restored.status_code == 200
    assert {offer_id: row["share"] for offer_id, row in _links(restored.json()).items()} == {
        101: 25,
        102: 25,
        103: 25,
        104: 25,
    }
    assert _links(restored.json())[102]["sync_state"] == "synced"
    assert gateway.call_count("PUT", "/") == 0


def test_bring_back_of_a_remote_tombstone_is_pending_restore(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    gateway._streams[8102].offers = [
        item for item in gateway._streams[8102].offers if item.offer_id != 101
    ]
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch").json()
    stream_id = _landings(fetched)["id"]
    link_id = _links(fetched)[101]["id"]
    restored = client.post(f"/api/streams/{stream_id}/links/{link_id}/bring-back")
    assert restored.status_code == 200
    assert _links(restored.json())[101]["sync_state"] == "pending_restore"
    assert _links(restored.json())[101]["status"] == "active"
    assert _landings(restored.json())["dirty"] is True


def test_pin_and_unpin_keep_shares(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, _gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    link_id = _links(opened)[102]["id"]
    pinned = client.post(f"/api/streams/{stream_id}/links/{link_id}/pin")
    assert pinned.status_code == 200
    assert _landings(pinned.json())["dirty"] is False
    assert _links(pinned.json())[102]["pinned"] is True
    assert _links(pinned.json())[102]["share"] == 33
    again = client.post(f"/api/streams/{stream_id}/links/{link_id}/pin")
    assert again.status_code == 200
    assert _links(again.json())[102]["share"] == 33
    unpinned = client.post(f"/api/streams/{stream_id}/links/{link_id}/unpin")
    assert unpinned.status_code == 200
    assert _links(unpinned.json())[102]["pinned"] is False
    assert _links(unpinned.json())[102]["share"] == 33
    assert _landings(unpinned.json())["dirty"] is False


def test_redirect_stream_and_unknown_offer_are_rejected(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    streams = opened["streams"]
    assert isinstance(streams, list)
    forced = streams[0]["id"]
    rejected = client.post(f"/api/streams/{forced}/offers", json={"offer_id": 104})
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "not_editable"
    assert gateway.call_count("GET", "/offers/104") == 0
    missing = client.post(
        f"/api/streams/{_landings(opened)['id']}/offers",
        json={"offer_id": 999},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_pinned_over_100_rejects_the_add(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, _gateway = api
    opened = _open(client)
    with engine.begin() as connection:
        connection.execute(
            text("update offer_links set share = 60, pinned = true where offer_id = 101")
        )
        connection.execute(
            text("update offer_links set share = 50, pinned = true where offer_id = 102")
        )
    added = client.post(f"/api/streams/{_landings(opened)['id']}/offers", json={"offer_id": 104})
    assert added.status_code == 422
    assert added.json()["error"]["code"] == "pinned_over_100"
    current = client.get(f"/api/campaigns/{opened['id']}").json()
    assert _links(current)[101]["share"] == 60
    assert 104 not in _links(current)


def test_offer_search_filters_locally(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    assert client.get("/api/offers", params={"q": " "}).json() == []
    assert _exact(gateway, "GET", "/offers") == 0
    too_long = client.get("/api/offers", params={"q": "x" * 65})
    assert too_long.status_code == 422
    found = client.get("/api/offers", params={"q": "cinder"}).json()
    assert [item["id"] for item in found] == [106, 104]
    by_id = client.get(
        "/api/offers",
        params={"q": "10", "stream_id": _landings(opened)["id"]},
    ).json()
    assert [item["id"] for item in by_id] == [108, 107, 106, 105, 104]
    assert _exact(gateway, "GET", "/offers") == 2


def test_fetch_is_rejected_while_an_add_is_dirty(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    stream_id = _landings(opened)["id"]
    added = client.post(f"/api/streams/{stream_id}/offers", json={"offer_id": 104})
    assert added.status_code == 200
    before = len(gateway.calls)
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 409
    assert fetched.json()["error"]["code"] == "dirty"
    assert len(gateway.calls) == before
