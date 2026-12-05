"""Parallel create, push, fetch, and local edits must not overlap a campaign."""

import threading
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.config import Settings
from app.db import wipe_tables
from app.integrations.keitaro.fake import FakeKeitaroGateway
from app.main import create_app
from app.persistence.orm import CampaignMirror
from app.persistence.version import bump_version
from app.services.create_campaign import CreateCampaignService
from app.services.editor import EditorService
from app.services.errors import ServiceError
from app.services.publish import PublishService
from app.services.reconcile import ReconcileService

pytestmark = pytest.mark.usefixtures("engine")


@pytest.fixture
def api(engine: Engine) -> Iterator[tuple[TestClient, FakeKeitaroGateway]]:
    url = engine.url.render_as_string(hide_password=False)
    application = create_app(
        Settings(database_url=url, keitaro_mode="fake", keitaro_api_key="", seed_demo=False)
    )
    gateway = FakeKeitaroGateway()
    application.state.gateway = gateway
    with TestClient(application) as client:
        yield client, gateway
    with engine.begin() as connection:
        wipe_tables(connection)
    application.state.engine.dispose()


def test_stale_version_is_rejected(api: tuple[TestClient, FakeKeitaroGateway]) -> None:
    client, _gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert opened.status_code == 200
    campaign_id = uuid.UUID(opened.json()["id"])
    sessions = client.app.state.sessions
    with sessions() as session:
        campaign = session.get(CampaignMirror, campaign_id)
        assert campaign is not None
        expected = campaign.version
        bump_version(session, campaign_id, expected)
        session.commit()
    with sessions() as session:
        with pytest.raises(ServiceError) as caught:
            bump_version(session, campaign_id, expected)
    assert caught.value.code == "stale"


def test_one_edit_bumps_the_version_by_one(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
) -> None:
    client, gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    campaign_id = opened.json()["id"]
    stream_id = uuid.UUID(opened.json()["streams"][1]["id"])
    with engine.connect() as connection:
        before = connection.execute(
            text("select version from campaign_mirrors where id = :id"),
            {"id": campaign_id},
        ).scalar_one()
    EditorService(client.app.state.sessions, gateway).add(stream_id, 104)
    with engine.connect() as connection:
        after = connection.execute(
            text("select version from campaign_mirrors where id = :id"),
            {"id": campaign_id},
        ).scalar_one()
    assert after == before + 1


def test_parallel_resume_creates_one_campaign(
    api: tuple[TestClient, FakeKeitaroGateway],
    engine: Engine,
) -> None:
    client, gateway = api
    original_list = gateway.list_campaigns

    def stop_before_create() -> list[object]:
        gateway.list_campaigns = original_list  # type: ignore[method-assign]
        raise RuntimeError("stop before post")

    gateway.list_campaigns = stop_before_create  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="stop before post"):
        client.post(
            "/api/campaigns",
            json={"name": "Race", "geo": "AU", "offer_id": 101},
            headers={"Idempotency-Key": "race-create"},
        )
    with engine.connect() as connection:
        operation_id = connection.execute(
            text("select id::text from sync_operations where idempotency_key = 'race-create'")
        ).scalar_one()
    service = CreateCampaignService(client.app.state.sessions, gateway)
    barrier = threading.Barrier(2)

    def listed() -> list[object]:
        rows = original_list()
        try:
            barrier.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return rows

    gateway.list_campaigns = listed  # type: ignore[method-assign]
    errors: list[BaseException] = []

    def resume() -> None:
        try:
            service.resume(uuid.UUID(operation_id))
        except BaseException as exc:  # noqa: BLE001 - the test records worker failures
            errors.append(exc)

    workers = [threading.Thread(target=resume) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert errors == []
    assert gateway.call_count("POST", "/campaigns") == 1


def test_fetch_and_cancel_wait_behind_a_running_push(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    assert opened.status_code == 200
    campaign_id = uuid.UUID(opened.json()["id"])
    stream_id = uuid.UUID(opened.json()["streams"][1]["id"])
    sessions = client.app.state.sessions
    editor = EditorService(sessions, gateway)
    editor.add(stream_id, 104)
    entered = threading.Event()
    release = threading.Event()
    original = gateway.update_stream_offers

    def held(stream: int, body: list[object]) -> object:
        entered.set()
        assert release.wait(timeout=2)
        return original(stream, body)  # type: ignore[arg-type]

    gateway.update_stream_offers = held  # type: ignore[method-assign]
    publish = PublishService(sessions, gateway)
    reconcile = ReconcileService(sessions, gateway)
    outcome: list[BaseException | None] = []

    def push() -> None:
        try:
            publish.push(stream_id)
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001
            outcome.append(exc)

    worker = threading.Thread(target=push)
    worker.start()
    assert entered.wait(timeout=2)
    with pytest.raises(ServiceError, match="already running") as fetched:
        reconcile.fetch(campaign_id)
    assert fetched.value.status_code == 409
    assert fetched.value.code == "busy"
    with pytest.raises(ServiceError, match="already running") as cancelled:
        publish.cancel(stream_id)
    assert cancelled.value.code == "busy"
    release.set()
    worker.join()
    assert outcome == [None]


def test_parallel_adds_do_not_both_commit(
    api: tuple[TestClient, FakeKeitaroGateway],
) -> None:
    client, gateway = api
    opened = client.post("/api/campaigns/open", json={"keitaro_campaign_id": 510})
    stream_id = uuid.UUID(opened.json()["streams"][1]["id"])
    editor = EditorService(client.app.state.sessions, gateway)
    original = gateway.get_offer
    barrier = threading.Barrier(2)

    def slow(offer_id: int) -> object:
        offer = original(offer_id)
        if offer_id in {104, 105}:
            try:
                barrier.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass
        return offer

    gateway.get_offer = slow  # type: ignore[method-assign]
    codes: list[str] = []

    def add(offer_id: int) -> None:
        try:
            editor.add(stream_id, offer_id)
            codes.append("ok")
        except ServiceError as exc:
            codes.append(exc.code)

    workers = [threading.Thread(target=add, args=(104,)), threading.Thread(target=add, args=(105,))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert sorted(codes) == ["busy", "ok"]
