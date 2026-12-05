"""Real mode refuses a bad prefix and will not write an unprefixed campaign."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.main import create_app

pytestmark = pytest.mark.usefixtures("engine")
PREFIX = "test_ivanov_"


@pytest.fixture
def api(engine: Engine) -> Iterator[tuple[TestClient, FakeKeitaroGateway]]:
    url = engine.url.render_as_string(hide_password=False)
    application = create_app(
        Settings(
            database_url=url,
            keitaro_mode="real",
            keitaro_api_key="",
            campaign_name_prefix=PREFIX,
            seed_demo=False,
        )
    )
    gateway = FakeKeitaroGateway()
    application.state.gateway = gateway
    with TestClient(application) as client:
        yield client, gateway
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE offer_links, stream_mirrors, sync_operations, "
                "campaign_mirrors RESTART IDENTITY CASCADE"
            )
        )
    application.state.engine.dispose()


def test_real_mode_rejects_a_bad_prefix(engine: Engine) -> None:
    url = engine.url.render_as_string(hide_password=False)
    with pytest.raises(RuntimeError, match="CAMPAIGN_NAME_PREFIX"):
        create_app(Settings(database_url=url, keitaro_mode="real", campaign_name_prefix=""))
    with pytest.raises(RuntimeError, match="CAMPAIGN_NAME_PREFIX"):
        create_app(
            Settings(database_url=url, keitaro_mode="real", campaign_name_prefix="campaign_")
        )


def test_real_mode_open_does_not_write_an_unprefixed_campaign(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert opened.status_code == 409
    assert opened.json()["error"]["code"] == "prefix_required"
    assert gateway.call_count("POST", "/") == 0
    assert gateway.call_count("PUT", "/") == 0
    assert client.get("/api/campaigns").json() == []


def test_real_mode_applies_the_prefix_once(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    created = client.post(
        "/api/campaigns",
        json={"name": "Lane", "geo": "AU", "offer_id": 101},
        headers={"Idempotency-Key": "prefixed-once"},
    )
    assert created.status_code == 201
    assert created.json()["campaign"]["name"] == "test_ivanov_Lane"
    again = client.post(
        "/api/campaigns",
        json={"name": "test_ivanov_Lane", "geo": "AU", "offer_id": 101},
        headers={"Idempotency-Key": "already-prefixed"},
    )
    assert again.status_code == 201
    assert again.json()["campaign"]["name"] == "test_ivanov_Lane"
    remote_names = [item.name for item in gateway.list_campaigns()]
    assert remote_names.count("test_ivanov_Lane") == 2
    assert "test_ivanov_test_ivanov_Lane" not in remote_names


def test_real_mode_push_and_fetch_skip_an_unprefixed_campaign(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
) -> None:
    client, gateway = api
    created = client.post(
        "/api/campaigns",
        json={"name": "Lane", "geo": "AU", "offer_id": 101},
        headers={"Idempotency-Key": "then-rename"},
    )
    assert created.status_code == 201
    campaign_id = created.json()["campaign"]["id"]
    stream_id = created.json()["campaign"]["streams"][1]["id"]
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE campaign_mirrors SET name = 'Harbor demo' WHERE id = :id"),
            {"id": campaign_id},
        )
    before = len(gateway.calls)
    fetched = client.post(f"/api/campaigns/{campaign_id}/fetch")
    assert fetched.status_code == 409
    assert fetched.json()["error"]["code"] == "prefix_required"
    pushed = client.post(f"/api/streams/{stream_id}/push")
    assert pushed.status_code == 409
    assert pushed.json()["error"]["code"] == "prefix_required"
    assert len(gateway.calls) == before
