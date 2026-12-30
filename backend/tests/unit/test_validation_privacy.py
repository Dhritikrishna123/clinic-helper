"""DEP-01: framework validation details must not reveal patient input."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_invalid_patient_input_is_not_echoed() -> None:
    marker = "synthetic-private-marker"
    with TestClient(create_app()) as client:
        result = client.post(
            "/api/v1/organizations/example/branches/demo/patients",
            json={"displayName": marker, "birthYear": marker},
            headers={"Origin": "http://localhost:3000"},
        )

    assert result.status_code == 422
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json() == {
        "error": {
            "code": "VALIDATION_ERROR",
            "kind": "validation",
            "requestId": result.headers["X-Request-Id"],
        }
    }
    assert marker not in result.text
