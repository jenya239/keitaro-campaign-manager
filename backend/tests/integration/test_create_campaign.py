"""Create-campaign flow against Postgres and the fake tracker. CC-01..CC-10."""

from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.integrations.keitaro.models import (
    Domain,
    Group,
    RemoteCampaign,
    RemoteStream,
    TrafficSource,
)
from app.main import create_app
from app.services.create_campaign import CreateCampaignService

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


def _body(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {"name": "Harbor lane", "geo": "au", "offer_id": 101}
    payload.update(overrides)
    return payload


@pytest.fixture
def prefixed_api(
    database_url: str, engine: Engine
) -> Iterator[tuple[TestClient, FakeKeitaroGateway]]:
    application = create_app(
        Settings(
            database_url=database_url,
            keitaro_mode="fake",
            keitaro_api_key="",
            seed_demo=False,
            campaign_name_prefix="test_sample_",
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


def test_create_validation(api: tuple[TestClient, FakeKeitaroGateway], engine: Engine) -> None:
    client, gateway = api
    assert client.post("/api/campaigns", json=_body(name="  ")).status_code == 422
    assert client.post("/api/campaigns", json=_body(geo="UK")).status_code == 422
    assert client.post("/api/campaigns", json=_body(geo="ZZ")).status_code == 422
    assert client.post("/api/campaigns", json=_body(offer_id=0)).status_code == 422
    assert client.post("/api/campaigns", json=_body(domain_id=-3)).status_code == 422
    with engine.connect() as connection:
        operations = connection.execute(text("select count(*) from sync_operations")).scalar_one()
    assert operations == 0
    assert gateway.calls == []
    assert client.get("/api/campaigns").json() == []


def test_name_prefix_is_applied_once(
    prefixed_api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = prefixed_api
    blank = client.post("/api/campaigns", json=_body(name="  "))
    assert blank.status_code == 422
    created = client.post(
        "/api/campaigns",
        json=_body(name="campaign1"),
        headers={"Idempotency-Key": "prefixed"},
    )
    assert created.status_code == 201
    assert created.json()["campaign"]["name"] == "test_sample_campaign1"
    already = client.post(
        "/api/campaigns",
        json=_body(name="test_sample_campaign2"),
        headers={"Idempotency-Key": "already-prefixed"},
    )
    assert already.status_code == 201
    assert already.json()["campaign"]["name"] == "test_sample_campaign2"
    assert gateway.call_count("POST", "/campaigns") == 2
    with engine.connect() as connection:
        names = connection.execute(
            text("select name from campaign_mirrors order by name")
        ).scalars()
    assert list(names) == ["test_sample_campaign1", "test_sample_campaign2"]


def test_missing_offer_creates_nothing(
    api: tuple[TestClient, FakeKeitaroGateway], engine: Engine
) -> None:
    client, gateway = api
    first = client.post(
        "/api/campaigns",
        json=_body(offer_id=999),
        headers={"Idempotency-Key": "missing-offer"},
    )
    assert first.status_code == 404
    assert first.json()["error"]["code"] == "not_found"
    assert first.json()["campaign"] is None
    assert gateway.call_count("POST", "/campaigns") == 0
    assert gateway.call_count("POST", "/streams") == 0
    replay = client.post(
        "/api/campaigns",
        json=_body(offer_id=999),
        headers={"Idempotency-Key": "missing-offer"},
    )
    assert replay.status_code == 404
    assert replay.json()["operation"]["id"] == first.json()["operation"]["id"]
    assert gateway.call_count("GET", "/offers/999") == 1
    with engine.connect() as connection:
        campaigns = connection.execute(text("select count(*) from campaign_mirrors")).scalar_one()
    assert campaigns == 0


def test_bindings_required(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    gateway._domains.clear()
    response = client.post("/api/campaigns", json=_body())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "bindings_missing"
    assert response.json()["campaign"] is None
    assert gateway.call_count("POST", "/campaigns") == 0


def test_explicit_bindings_win_over_the_lowest_id(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    gateway._domains[2] = Domain(id=2, name="early.example.test", state="active")
    gateway._groups[1] = Group(id=1, name="Earlier campaigns", type="campaigns")
    gateway._sources[1] = TrafficSource(id=1, name="Earlier Ads", state="active")
    response = client.post(
        "/api/campaigns",
        json=_body(domain_id=7, group_id=3, traffic_source_id=4),
    )
    assert response.status_code == 201
    campaign = response.json()["campaign"]
    assert campaign["domain_id"] == 7
    assert campaign["group_id"] == 3
    assert campaign["traffic_source_id"] == 4
    assert campaign["domain_binding_confirmed"] is False


def test_lowest_active_binding_is_the_default(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    gateway._domains[1] = Domain(id=1, name="gone.example.test", state="deleted")
    gateway._domains[2] = Domain(id=2, name="early.example.test", state="active")
    gateway._groups[1] = Group(id=1, name="Not campaigns", type="landings")
    gateway._sources[1] = TrafficSource(id=1, name="Off", state="disabled")
    response = client.post("/api/campaigns", json=_body())
    assert response.status_code == 201
    campaign = response.json()["campaign"]
    assert campaign["domain_id"] == 2
    assert campaign["group_id"] == 3
    assert campaign["traffic_source_id"] == 4
    parked = next(item for item in gateway.list_domains() if item.id == 2)
    assert parked.default_campaign_id is None


def test_catalog_missing_stops_early(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    gateway._filters = []
    missing_filter = client.post(
        "/api/campaigns", json=_body(), headers={"Idempotency-Key": "no-filter"}
    )
    assert missing_filter.status_code == 422
    assert missing_filter.json()["error"]["code"] == "catalog_missing"
    gateway._filters = list(FakeKeitaroGateway()._filters)
    gateway._actions = []
    missing_action = client.post(
        "/api/campaigns", json=_body(), headers={"Idempotency-Key": "no-action"}
    )
    assert missing_action.status_code == 422
    assert missing_action.json()["error"]["code"] == "catalog_missing"
    assert gateway.call_count("POST", "/campaigns") == 0
    assert missing_filter.json()["campaign"] is None


def test_stream_shapes_and_idempotent_replay(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    headers = {"Idempotency-Key": "harbor-lane"}
    first = client.post("/api/campaigns", json=_body(name="  Harbor lane  "), headers=headers)
    assert first.status_code == 201
    body = first.json()
    assert body["error"] is None
    assert body["operation"]["status"] == "succeeded"
    assert [step["status"] for step in body["operation"]["steps"]] == ["succeeded"] * 8
    campaign = body["campaign"]
    assert campaign["status"] == "ready"
    assert campaign["geo"] == "AU"
    assert campaign["name"] == "Harbor lane"
    assert campaign["domain_binding_confirmed"] is False
    assert campaign["domain_id"] == 7
    assert campaign["group_id"] == 3
    assert campaign["traffic_source_id"] == 4
    forced, fallback = campaign["streams"]
    assert forced["stream_type"] == "forced"
    assert forced["position"] == 1
    assert forced["schema"] == "redirect"
    assert forced["action_type"] == "http"
    assert forced["action_payload"] == "https://www.google.com/"
    assert forced["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU"]}]
    assert forced["links"] == []
    assert forced["dirty"] is False
    assert fallback["stream_type"] == "default"
    assert fallback["position"] == 2
    assert fallback["schema"] == "landings"
    assert fallback["links"][0]["offer_id"] == 101
    assert fallback["links"][0]["share"] == 100
    assert fallback["links"][0]["status"] == "active"
    assert fallback["dirty"] is False
    remote_id = campaign["keitaro_campaign_id"]
    remote_streams = gateway.list_streams(remote_id)
    assert [(item.stream_type, item.position, item.schema_name) for item in remote_streams] == [
        ("forced", 1, "redirect"),
        ("default", 2, "landings"),
    ]
    assert remote_streams[0].filters[0].payload == ("AU",)
    assert remote_streams[0].action_payload == "https://www.google.com/"
    assert [(item.offer_id, item.share, item.state) for item in remote_streams[1].offers] == [
        (101, 100, "active")
    ]
    domain = next(item for item in gateway.list_domains() if item.id == 7)
    assert domain.default_campaign_id is None
    assert gateway.call_count("DELETE", "/") == 0
    _assert_call_order(gateway)
    replay = client.post("/api/campaigns", json=_body(), headers=headers)
    assert replay.status_code == 200
    assert replay.json()["operation"]["id"] == body["operation"]["id"]
    assert replay.json()["campaign"]["keitaro_campaign_id"] == remote_id
    assert gateway.call_count("POST", "/campaigns") == 1
    assert gateway.call_count("POST", "/streams") == 2
    listed = client.get("/api/campaigns").json()
    assert [item["id"] for item in listed] == [campaign["id"]]
    fetched = client.get(f"/api/campaigns/{campaign['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["alias"] == campaign["alias"]
    assert client.get("/api/campaigns/00000000-0000-0000-0000-000000000000").status_code == 404


def test_partial_failure_resume_no_duplicates(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, gateway = api
    gateway.arm_fault(method="POST", path_contains="/streams", status_code=500, times=1, skip=1)
    failed = client.post(
        "/api/campaigns",
        json=_body(geo="DE", offer_id=104),
        headers={"Idempotency-Key": "partial-de"},
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "keitaro_unavailable"
    assert failed.json()["campaign"]["status"] == "partial"
    assert [item["role"] for item in failed.json()["campaign"]["streams"]] == ["filtered_redirect"]
    remote_ids = [item for item in gateway._campaigns if item != 510]
    assert remote_ids == [520]
    forced = gateway.list_streams(520)
    assert len(forced) == 1
    assert forced[0].stream_type == "forced"
    assert gateway.call_count("POST", "/campaigns") == 1
    assert gateway.call_count("POST", "/streams") == 2
    assert gateway.call_count("DELETE", "/") == 0
    held = client.post(
        "/api/campaigns",
        json=_body(geo="DE", offer_id=104),
        headers={"Idempotency-Key": "partial-de"},
    )
    assert held.status_code == 502
    assert gateway.call_count("POST", "/streams") == 2
    operation_id = failed.json()["operation"]["id"]
    resumed = client.post(f"/api/operations/{operation_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["error"] is None
    campaign = resumed.json()["campaign"]
    assert campaign["status"] == "ready"
    assert [item["stream_type"] for item in campaign["streams"]] == ["forced", "default"]
    assert campaign["streams"][0]["keitaro_stream_id"] == forced[0].id
    assert campaign["streams"][1]["links"][0]["offer_id"] == 104
    assert campaign["streams"][1]["links"][0]["share"] == 100
    remote = gateway.list_streams(520)
    assert [item.id for item in remote][0] == forced[0].id
    assert len(remote) == 2
    assert gateway.call_count("POST", "/campaigns") == 1
    assert gateway.call_count("POST", "/streams") == 3
    assert [item for item in gateway._campaigns if item != 510] == [520]
    again = client.post(f"/api/operations/{operation_id}/resume")
    assert again.status_code == 200
    assert len(gateway.list_streams(520)) == 2
    assert gateway.call_count("POST", "/streams") == 3
    assert gateway.call_count("DELETE", "/") == 0


def test_verify_mismatch_keeps_the_remote_campaign(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api

    class _Renamed:
        def get_campaign(self, campaign_id: int) -> RemoteCampaign:
            return replace(gateway.get_campaign(campaign_id), name="not-the-requested-name")

        def __getattr__(self, name: str) -> object:
            return getattr(gateway, name)

    client.app.state.gateway = _Renamed()
    response = client.post("/api/campaigns", json=_body())
    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "verify_failed"
    assert "name" in body["error"]["details"]["problems"]
    assert body["operation"]["status"] == "needs_attention"
    assert body["campaign"]["status"] == "needs_attention"
    assert body["campaign"]["keitaro_campaign_id"] == 520
    assert gateway.get_campaign(520).name == "Harbor lane"
    assert gateway.call_count("DELETE", "/") == 0
    assert len(gateway.list_streams(520)) == 2


def test_omitted_read_back_fields_are_unverifiable(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    original_campaign = gateway.get_campaign
    original_streams = gateway.list_streams

    def campaign(campaign_id: int) -> RemoteCampaign:
        return replace(
            original_campaign(campaign_id),
            campaign_type=None,
            state=None,
            domain_id=None,
        )

    def streams(campaign_id: int) -> list[RemoteStream]:
        return [
            replace(item, position=None, state=None, filters=None)
            for item in original_streams(campaign_id)
        ]

    gateway.get_campaign = campaign  # type: ignore[method-assign]
    gateway.list_streams = streams  # type: ignore[method-assign]
    response = client.post("/api/campaigns", json=_body(name="Omitted fields"))
    assert response.status_code == 201
    assert response.json()["operation"]["unverifiable"] == [
        "rotation type",
        "campaign state",
        "domain",
        "filtered stream position",
        "filtered stream state",
        "country filter",
        "fallback stream position",
        "fallback stream state",
    ]
    assert response.json()["campaign"]["status"] == "ready"


@pytest.mark.parametrize(
    ("mutate", "problem"),
    [
        ("rotation", "rotation type"),
        ("campaign_state", "campaign state"),
        ("position", "filtered stream position"),
        ("order", "stream order"),
        ("country", "country filter"),
        ("domain", "domain"),
        ("extra", "stream count"),
        ("fallback_state", "fallback stream state"),
    ],
)
def test_wrong_read_back_is_a_mismatch(
    api: tuple[TestClient, FakeKeitaroGateway],
    mutate: str,
    problem: str,
) -> None:
    client, gateway = api
    original_campaign = gateway.get_campaign
    original_streams = gateway.list_streams

    def campaign(campaign_id: int) -> RemoteCampaign:
        remote = original_campaign(campaign_id)
        if mutate == "rotation":
            return replace(remote, campaign_type="weight")
        if mutate == "campaign_state":
            return replace(remote, state="disabled")
        if mutate == "domain":
            return replace(remote, domain_id=99)
        return remote

    def streams(campaign_id: int) -> list[RemoteStream]:
        rows = list(original_streams(campaign_id))
        if len(rows) < 2:
            return rows
        if mutate == "position":
            rows[0] = replace(rows[0], position=9)
        elif mutate == "order":
            rows[0] = replace(rows[0], position=2)
            rows[1] = replace(rows[1], position=1)
        elif mutate == "country":
            assert rows[0].filters is not None
            rows[0] = replace(rows[0], filters=(replace(rows[0].filters[0], payload=("NZ",)),))
        elif mutate == "extra":
            rows.append(replace(rows[1], id=999, name="Extra", stream_type="regular", position=3))
        elif mutate == "fallback_state":
            rows[1] = replace(rows[1], state="disabled")
        return rows

    gateway.get_campaign = campaign  # type: ignore[method-assign]
    gateway.list_streams = streams  # type: ignore[method-assign]
    response = client.post("/api/campaigns", json=_body(name=f"Wrong {mutate}"))
    assert response.status_code == 502, mutate
    assert problem in response.json()["error"]["details"]["problems"]
    assert response.json()["campaign"]["status"] == "needs_attention"


def test_same_key_rejects_a_different_payload(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    headers = {"Idempotency-Key": "same-key"}
    first = client.post("/api/campaigns", json=_body(name="Harbor lane"), headers=headers)
    assert first.status_code == 201
    second = client.post("/api/campaigns", json=_body(name="Other lane"), headers=headers)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "idempotency_conflict"
    assert gateway.call_count("POST", "/campaigns") == 1


def test_lost_journal_commit_does_not_create_a_second_campaign(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
    monkeypatch: MonkeyPatch,
) -> None:
    client, gateway = api
    original = CreateCampaignService._succeed

    def lost(self: CreateCampaignService, operation_id: object, name: str, result: object) -> None:
        if name == "create_campaign":
            raise RuntimeError("journal commit lost")
        original(self, operation_id, name, result)  # type: ignore[arg-type]

    monkeypatch.setattr(CreateCampaignService, "_succeed", lost)
    with pytest.raises(RuntimeError, match="journal commit lost"):
        client.post("/api/campaigns", json=_body(), headers={"Idempotency-Key": "lost-journal"})
    monkeypatch.setattr(CreateCampaignService, "_succeed", original)
    with engine.connect() as connection:
        operation_id = connection.execute(
            text("select id::text from sync_operations where idempotency_key = 'lost-journal'")
        ).scalar_one()
    resumed = client.post(f"/api/operations/{operation_id}/resume")
    assert resumed.status_code == 200
    assert gateway.call_count("POST", "/campaigns") == 1
    assert resumed.json()["campaign"]["status"] == "ready"


def _assert_call_order(gateway: FakeKeitaroGateway) -> None:
    calls = gateway.calls
    offer = _index(calls, "GET", "/offers/101")
    filters = _index(calls, "GET", "/stream_filters")
    actions = _index(calls, "GET", "/streams_actions")
    created = _index(calls, "POST", "/campaigns")
    streams = [index for index, call in enumerate(calls) if call == ("POST", "/streams")]
    assert offer < filters < actions < created < streams[0] < streams[1]


def _index(calls: list[tuple[str, str]], method: str, path: str) -> int:
    return next(index for index, call in enumerate(calls) if call == (method, path))
