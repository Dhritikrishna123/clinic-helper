from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app


def test_health_live_returns_ok_and_request_id() -> None:
    app = create_app()
    client = TestClient(app)

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-Id"].startswith("req_")


def test_health_ready_returns_200_when_db_reachable() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("app.main.check_db_connection", return_value=True):
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert response.headers["Cache-Control"] == "no-store"


def test_health_ready_returns_safe_503_envelope_when_db_unreachable() -> None:
    app = create_app()
    client = TestClient(app)

    with patch("app.main.check_db_connection", return_value=False):
        response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert body["error"]["kind"] == "unavailable"
    assert body["error"]["requestId"] == response.headers["X-Request-Id"]
    assert "postgres" not in response.text.lower()
    assert "traceback" not in response.text.lower()
    assert response.headers["Cache-Control"] == "no-store"
