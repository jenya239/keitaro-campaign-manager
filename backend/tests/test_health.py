from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_reports_fake_mode_without_a_key() -> None:
    app = create_app(Settings(keitaro_mode="fake", keitaro_api_key=""))
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["mode"] == "fake"
    assert body["keitaro"] == "fake"
    assert body["campaign_name_prefix"] == ""
    assert "api_key" not in response.text
    assert "Api-Key" not in response.text


def test_health_reports_a_configured_name_prefix() -> None:
    app = create_app(
        Settings(keitaro_mode="fake", keitaro_api_key="", campaign_name_prefix="test_sample_")
    )
    body = TestClient(app).get("/api/health").json()
    assert body["campaign_name_prefix"] == "test_sample_"
