from fastapi.testclient import TestClient

from api.main import create_app


def test_health_is_public() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_match_requires_api_key(monkeypatch) -> None:
    monkeypatch.setenv("API_KEY", "local-test-key")
    client = TestClient(create_app())
    response = client.post("/match", json={"profile": {"lvr": "0.5"}})
    assert response.status_code == 401


def test_match_returns_citations_and_unknown_threshold(monkeypatch) -> None:
    monkeypatch.setenv("API_KEY", "local-test-key")
    client = TestClient(create_app())
    response = client.post(
        "/match",
        headers={"x-api-key": "local-test-key"},
        json={"profile": {"lvr": "0.70", "loan_purpose": "owner_occupied"}},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["matches"] == []
    assert result["no_confident_match"] is True
    assert result["near_matches"][0]["status"] == "needs_review"
    source = result["near_matches"][0]["outcomes"][0]["source"]["source_file"]
    assert source == "test-lender-synthetic.json"


def test_match_rejects_json_float_profile_value(monkeypatch) -> None:
    monkeypatch.setenv("API_KEY", "local-test-key")
    client = TestClient(create_app())
    response = client.post(
        "/match",
        headers={"x-api-key": "local-test-key"},
        json={"profile": {"lvr": 0.7}},
    )
    assert response.status_code == 422
