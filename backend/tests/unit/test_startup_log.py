import logging

from pytest import LogCaptureFixture

from app.config import Settings
from app.main import create_app


def test_startup_log_names_the_mode_and_omits_the_key(caplog: LogCaptureFixture) -> None:
    secret = "super-secret-value"
    with caplog.at_level(logging.INFO, logger="app.startup"):
        application = create_app(
            Settings(
                database_url="postgresql+psycopg://app:app@localhost:5432/campaigns_test",
                keitaro_mode="fake",
                keitaro_api_key=secret,
                keitaro_url="https://tracker.example.test",
                seed_demo=False,
            )
        )
    application.state.engine.dispose()
    text = caplog.text
    assert "mode=fake" in text
    assert "key_present=yes" in text
    assert secret not in text
    assert "tracker.example.test" not in text
