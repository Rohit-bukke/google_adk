"""Automated integration tests for Carbon Coach FastAPI endpoints."""

import os
import pytest
from fastapi.testclient import TestClient
from api.main import app, ADMIN_TOKEN
from core.storage import log_activity, init_db, DEFAULT_DB_PATH, get_db_connection

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db():
    init_db(DEFAULT_DB_PATH)
    with get_db_connection(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.commit()
    yield
    with get_db_connection(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM users")
        conn.commit()


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "SQLite" in data["storage"]


def test_activities_and_summary_endpoints():
    # Pre-log an activity in storage
    log_activity(
        user_id="test_user_api",
        category="travel",
        details={"mode": "bus", "input_distance_km": 12.0},
        kg_co2e=0.648,
        activity_date="2026-10-30",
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
    log_activity("u1", "travel", {}, 4.0, "2026-10-30", "Hostel_A", DEFAULT_DB_PATH)
    log_activity("u2", "travel", {}, 8.0, "2026-10-30", "Hostel_B", DEFAULT_DB_PATH)

    resp = client.get("/leaderboard?group_by=hostel&period=week")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["leaderboard"]) >= 2
    assert data["leaderboard"][0]["rank"] == 1


def test_knowledge_ingest_auth():
    # Without token -> 401
    unauth_resp = client.post("/knowledge/ingest", json={"knowledge_dir": "knowledge"})
    assert unauth_resp.status_code == 401

    # With valid token -> 200
    auth_resp = client.post(
        "/knowledge/ingest",
        json={"knowledge_dir": "knowledge"},
        headers={"X-Admin-Token": ADMIN_TOKEN}
    )
    assert auth_resp.status_code == 200
    assert auth_resp.json()["status"] == "success"


def test_persistence_survives_restart():
    # 1. Log activity
    log_activity("restart_user", "electricity", {"appliance": "ac", "hours": 4.0}, 4.296, "2026-10-30", db_path=DEFAULT_DB_PATH)

    # 2. Simulate server restart by creating a new TestClient instance
    fresh_client = TestClient(app)
    resp = fresh_client.get("/activities/restart_user")
    assert resp.status_code == 200
    assert resp.json()["total_count"] == 1
    assert resp.json()["activities"][0]["kg_co2e"] == 4.296
