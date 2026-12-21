"""Automated integration tests for Carbon Coach FastAPI endpoints."""

from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from api.dependencies import get_knowledge_ingestor
from api.main import app, chat_rate_limiter, ingest_rate_limiter
from core.storage import log_activity, init_db, DEFAULT_DB_PATH, db_session

client = TestClient(app)


def _today_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@pytest.fixture(autouse=True)
def clean_db():
    chat_rate_limiter.reset()
    ingest_rate_limiter.reset()
    init_db(DEFAULT_DB_PATH)
    with db_session(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM eval_telemetry")
    yield
    with db_session(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM eval_telemetry")


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "SQLite" in data["storage"]
    assert "X-Request-ID" in response.headers
    assert "X-Process-Time-Ms" in response.headers


def test_activities_and_summary_endpoints():
    today = _today_iso()
    log_activity(
        user_id="test_user_api",
        category="travel",
        details={"mode": "bus", "input_distance_km": 12.0},
        kg_co2e=0.648,
        activity_date=today,
        db_path=DEFAULT_DB_PATH,
    )

    # 1. Test GET /activities/{user_id}
    act_resp = client.get("/activities/test_user_api")
    assert act_resp.status_code == 200
    act_data = act_resp.json()
    assert act_data["total_count"] == 1
    assert act_data["activities"][0]["kg_co2e"] == 0.648

    # 2. Test GET /summary/{user_id}
    sum_resp = client.get("/summary/test_user_api?period=today")
    assert sum_resp.status_code == 200
    sum_data = sum_resp.json()
    assert sum_data["total_kg_co2e"] == 0.648
    assert sum_data["top_category"] == "travel"
    assert "benchmark" in sum_data


def test_leaderboard_endpoint():
    today = _today_iso()
    log_activity("u1", "travel", {}, 4.0, today, "Hostel_A", DEFAULT_DB_PATH)
    log_activity("u2", "travel", {}, 8.0, today, "Hostel_B", DEFAULT_DB_PATH)

    resp = client.get("/leaderboard?group_by=hostel&period=week")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["leaderboard"]) >= 2
    assert data["leaderboard"][0]["rank"] == 1


def test_knowledge_ingest_auth(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "test-secret-admin-token")

    # Without token -> 401
    unauth_resp = client.post("/knowledge/ingest", json={"knowledge_dir": "knowledge"})
    assert unauth_resp.status_code == 401

    # With wrong token -> 401
    wrong_resp = client.post(
        "/knowledge/ingest",
        json={"knowledge_dir": "knowledge"},
        headers={"X-Admin-Token": "wrong-token"},
    )
    assert wrong_resp.status_code == 401

    # With valid token -> 200 (inject fake ingestor via FastAPI DI override)
    def fake_ingestor(knowledge_dir: str):
        return {
            "status": "success",
            "files_indexed": 7,
            "chunks_indexed": 25,
            "collection_name": "carbon_knowledge",
            "persist_dir": "./chroma_data",
        }

    app.dependency_overrides[get_knowledge_ingestor] = lambda: fake_ingestor
    try:
        auth_resp = client.post(
            "/knowledge/ingest",
            json={"knowledge_dir": "knowledge"},
            headers={"X-Admin-Token": "test-secret-admin-token"},
        )
    finally:
        app.dependency_overrides.pop(get_knowledge_ingestor, None)

    assert auth_resp.status_code == 200
    assert auth_resp.json()["status"] == "success"


def test_persistence_survives_restart():
    today = _today_iso()
    log_activity(
        "restart_user",
        "electricity",
        {"appliance": "ac", "hours": 4.0},
        4.296,
        today,
        db_path=DEFAULT_DB_PATH,
    )

    fresh_client = TestClient(app)
    resp = fresh_client.get("/activities/restart_user")
    assert resp.status_code == 200
    assert resp.json()["total_count"] == 1
    assert resp.json()["activities"][0]["kg_co2e"] == 4.296
