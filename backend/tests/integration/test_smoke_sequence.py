"""The real-mode smoke sequence against the fake tracker. No network."""

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.config import Settings
from app.db import wipe_tables
from app.integrations.keitaro.fake import FakeKeitaroGateway

pytestmark = pytest.mark.usefixtures("engine")

_SPEC = importlib.util.spec_from_file_location(
    "smoke_real_script",
    Path(__file__).resolve().parents[2] / "scripts" / "smoke_real.py",
)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
run = _MODULE.run


@pytest.fixture
def offer_id() -> Iterator[None]:
    previous = os.environ.get("SMOKE_OFFER_ID")
    os.environ["SMOKE_OFFER_ID"] = "101"
    yield
    if previous is None:
        os.environ.pop("SMOKE_OFFER_ID", None)
    else:
        os.environ["SMOKE_OFFER_ID"] = previous


def test_smoke_sequence_only_touches_the_new_campaign(engine: Engine, offer_id: None) -> None:
    gateway = FakeKeitaroGateway()
    settings = Settings(
        database_url=engine.url.render_as_string(hide_password=False),
        keitaro_mode="real",
        keitaro_url="https://tracker.example.test",
        keitaro_api_key="fixture-key",
        campaign_name_prefix="test_ivanov_",
        seed_demo=False,
    )
    try:
        code = run(settings, gateway)
    finally:
        with engine.begin() as connection:
            wipe_tables(connection)
    assert code == 0
    posts = [path for method, path in gateway.calls if method == "POST" and path == "/campaigns"]
    assert posts == ["/campaigns"]
    assert gateway.call_count("DELETE", "/") == 0
    puts = [path for method, path in gateway.calls if method == "PUT"]
    assert puts
    assert all(not path.endswith("/8102") for path in puts)
    created = [item for item in gateway.list_campaigns() if item.id != 510]
    assert len(created) == 1
    assert created[0].name == "test_ivanov_campaign1"


def test_smoke_stops_after_the_read_when_no_offer_is_configured(engine: Engine) -> None:
    gateway = FakeKeitaroGateway()
    settings = Settings(
        database_url=engine.url.render_as_string(hide_password=False),
        keitaro_mode="real",
        keitaro_url="https://tracker.example.test",
        keitaro_api_key="fixture-key",
        campaign_name_prefix="test_ivanov_",
        seed_demo=False,
    )
    previous = os.environ.pop("SMOKE_OFFER_ID", None)
    try:
        code = run(settings, gateway)
    finally:
        if previous is not None:
            os.environ["SMOKE_OFFER_ID"] = previous
    assert code == 2
    assert gateway.call_count("POST", "/campaigns") == 0
