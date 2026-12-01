"""Open and fetch against Postgres and the fake tracker. ED-01..ED-04, ED-17."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import RemoteOfferLink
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


def _exact(gateway: FakeKeitaroGateway, method: str, path: str) -> int:
    return sum(1 for call in gateway.calls if call == (method, path))


def test_open_existing_is_idempotent(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    first = _open(client)
    assert first["name"] == "Harbor demo"
    assert first["geo"] is None
    assert first["seed_offer_id"] is None
    assert first["domain_id"] is None
    assert first["domain_binding_confirmed"] is False
    assert first["group_id"] == 3
    assert first["traffic_source_id"] == 4
    assert first["alias"] == "harbor-demo"
    assert first["status"] == "ready"
    streams = first["streams"]
    assert isinstance(streams, list)
    assert [item["stream_type"] for item in streams] == ["forced", "default"]
    assert streams[0]["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU"]}]
    assert streams[0]["action_payload"] == "https://www.google.com/"
    assert streams[0]["links"] == []
    links = streams[1]["links"]
    assert [(item["offer_id"], item["share"], item["creation_order"]) for item in links] == [
        (101, 33, 1),
        (102, 33, 2),
        (103, 34, 3),
    ]
    assert links[0]["name"].startswith("Northwind")
    assert all(item["dirty"] is False for item in streams)
    assert all(item["status"] == "active" for item in links)
    assert _exact(gateway, "GET", "/campaigns/510") == 1
    second = _open(client)
    assert second["id"] == first["id"]
    assert _exact(gateway, "GET", "/campaigns/510") == 1
    assert _exact(gateway, "GET", "/campaigns/510/streams") == 1
    listed = client.get("/api/campaigns").json()
    assert [item["id"] for item in listed] == [first["id"]]


def test_open_unknown_campaign_inserts_nothing(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = api
    response = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 999})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert gateway.call_count("POST", "/campaigns") == 0
    with engine.connect() as connection:
        count = connection.execute(text("select count(*) from campaign_mirrors")).scalar_one()
    assert count == 0


def test_fetch_does_not_normalise(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    _set_offers(
        gateway,
        [
            (70001, 101, "active", 40),
            (70002, 102, "active", 30),
            (70003, 103, "active", 20),
        ],
    )
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 200
    links = fetched.json()["streams"][1]["links"]
    assert [(item["offer_id"], item["share"]) for item in links] == [
        (101, 40),
        (102, 30),
        (103, 20),
    ]
    assert fetched.json()["streams"][1]["dirty"] is False
    assert gateway.call_count("PUT", "/streams") == 0


def test_fetch_marks_missing_removed_and_keeps_pin(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = api
    opened = _open(client)
    with engine.begin() as connection:
        connection.execute(text("update offer_links set pinned = true where offer_id = 101"))
    _set_offers(gateway, [(70002, 102, "active", 33), (70003, 103, "active", 34)])
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 200
    links = {item["offer_id"]: item for item in fetched.json()["streams"][1]["links"]}
    assert links[101]["share"] == 0
    assert links[101]["status"] == "removed"
    assert links[101]["sync_state"] == "removed_remote"
    assert links[101]["pinned"] is True
    assert links[101]["creation_order"] == 1
    assert links[101]["keitaro_link_id"] is None
    assert (links[102]["share"], links[103]["share"]) == (33, 34)
    assert fetched.json()["streams"][1]["dirty"] is False


def test_match_by_offer_id(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    original = opened["streams"][1]["links"][0]
    _set_offers(
        gateway,
        [
            (77777, 101, "active", 33),
            (70002, 102, "active", 33),
            (70003, 103, "active", 34),
        ],
    )
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    updated = fetched.json()["streams"][1]["links"][0]
    assert updated["id"] == original["id"]
    assert updated["keitaro_link_id"] == 77777
    assert updated["creation_order"] == 1


def test_fetch_appends_new_offers_and_keeps_disabled(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = _open(client)
    _set_offers(
        gateway,
        [
            (70001, 101, "active", 25),
            (70002, 102, "disabled", 10),
            (71050, 104, "active", 15),
        ],
    )
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 200
    links = {item["offer_id"]: item for item in fetched.json()["streams"][1]["links"]}
    assert links[101]["share"] == 25
    assert links[102]["status"] == "disabled"
    assert links[102]["sync_state"] == "disabled_remote"
    assert links[102]["share"] == 10
    assert links[103]["status"] == "removed"
    assert links[104]["creation_order"] == 4
    assert links[104]["share"] == 15
    assert links[104]["name"].startswith("104 ")
    assert fetched.json()["streams"][1]["dirty"] is False


def test_missing_offer_name_is_kept(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    previous = opened["streams"][1]["links"][2]["name"]
    del gateway._offers[103]
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 200
    kept = fetched.json()["streams"][1]["links"][2]
    assert kept["offer_id"] == 103
    assert kept["name"] == previous


def test_fetch_rejected_when_dirty(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = api
    opened = _open(client)
    with engine.begin() as connection:
        connection.execute(text("update offer_links set share = 10 where offer_id = 101"))
    _set_offers(
        gateway,
        [(70001, 101, "active", 99), (70002, 102, "active", 33), (70003, 103, "active", 34)],
    )
    before = len(gateway.calls)
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 409
    assert fetched.json()["error"]["code"] == "dirty"
    landings = fetched.json()["campaign"]["streams"][1]["links"]
    assert landings[0]["share"] == 10
    assert len(gateway.calls) == before
    with engine.connect() as connection:
        share = connection.execute(
            text("select share from offer_links where offer_id = 101")
        ).scalar_one()
    assert share == 10


def test_fetch_failure_leaves_rows(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    gateway.arm_fault(method="GET", path_contains="/streams", status_code=500, times=1)
    _set_offers(
        gateway,
        [(70001, 101, "active", 99), (70002, 102, "active", 33), (70003, 103, "active", 34)],
    )
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 502
    assert fetched.json()["error"]["code"] == "keitaro_unavailable"
    current = client.get(f"/api/campaigns/{opened['id']}").json()
    assert [(item["offer_id"], item["share"]) for item in current["streams"][1]["links"]] == [
        (101, 33),
        (102, 33),
        (103, 34),
    ]


def test_open_retries_a_partial_mirror(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = api
    gateway.arm_fault(method="GET", path_contains="/streams", status_code=500, times=1)
    failed = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert failed.status_code == 502
    with engine.connect() as connection:
        status = connection.execute(text("select status from campaign_mirrors")).scalar_one()
    assert status == "partial"
    opened = _open(client)
    assert opened["status"] == "ready"
    assert [item["stream_type"] for item in opened["streams"]] == ["forced", "default"]
    assert gateway.call_count("DELETE", "/") == 0


def test_fetch_drops_a_stream_missing_remotely(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    opened = _open(client)
    del gateway._streams[8101]
    fetched = client.post(f"/api/campaigns/{opened['id']}/fetch")
    assert fetched.status_code == 200
    assert [item["keitaro_stream_id"] for item in fetched.json()["streams"]] == [8102]


def test_fetch_after_create_keeps_the_fallback_share(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    created = client.post(
        "/api/campaigns",
        json={"name": "Harbor lane", "geo": "AU", "offer_id": 101},
        headers={"Idempotency-Key": "fetch-after-create"},
    )
    assert created.status_code == 201
    campaign = created.json()["campaign"]
    fetched = client.post(f"/api/campaigns/{campaign['id']}/fetch")
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["geo"] == "AU"
    assert body["seed_offer_id"] == 101
    assert body["streams"][1]["links"][0]["share"] == 100
    assert body["streams"][1]["dirty"] is False
    assert gateway.call_count("PUT", "/") == 0
    assert gateway.call_count("DELETE", "/") == 0


def _set_offers(gateway: FakeKeitaroGateway, rows: list[tuple[int, int, str, int]]) -> None:
    gateway._streams[8102].offers = [
        RemoteOfferLink(id=link_id, stream_id=8102, offer_id=offer_id, state=state, share=share)
        for link_id, offer_id, state, share in rows
    ]
