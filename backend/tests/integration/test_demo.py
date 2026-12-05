from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_demo_controls_are_hidden_outside_fake_mode(database_url: str) -> None:
    application = create_app(
        Settings(
            database_url=database_url,
            keitaro_mode="real",
            keitaro_url="",
            keitaro_api_key="",
            campaign_name_prefix="test_ivanov_",
            seed_demo=False,
        )
    )
    client = TestClient(application)
    response = client.post(
        "/api/demo/faults",
        json={"method": "PUT", "path_contains": "/streams", "status_code": 500},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    diverged = client.post("/api/demo/streams/8102/diverge")
    assert diverged.status_code == 404
    application.state.engine.dispose()
