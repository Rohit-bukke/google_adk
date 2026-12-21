"""Tests verifying clean Dependency Injection (DI), Protocol contracts, and Settings."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi.testclient import TestClient

from api.dependencies import (
    build_default_container,
    get_activity_repository,
    get_agent_executor,
    get_chat_rate_limiter,
    get_knowledge_ingestor,
)
from api.main import create_app
from core.config import Settings


class FakeActivityRepository:
    """In-memory fake implementing ActivityRepository Protocol."""

    def __init__(self) -> None:
        self._db_path = ":memory:"

    @property
    def db_path(self) -> str:
        return self._db_path

    def init_schema(self, create_indexes: bool = True) -> None:
        return None

    def check_health(self) -> Dict[str, Any]:
        return {"ok": True, "journal_mode": "memory", "foreign_keys": True}

    def register_user(self, user_id: str, name: Optional[str] = None, group_id: str = "g") -> Dict[str, Any]:
        return {"user_id": user_id, "name": name, "group_id": group_id}

    def log_activity(
        self,
        user_id: str,
        category: str,
        details: Dict[str, Any],
        kg_co2e: float,
        activity_date: Optional[str] = None,
        group_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {"status": "success", "activity_id": 1, "kg_co2e": kg_co2e}

    def get_activities(
        self,
        user_id: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        return [
            {
                "id": 99,
                "user_id": user_id,
                "category": "travel",
                "details": {"mode": "bus", "distance_km": 12.0},
                "kg_co2e": 0.648,
                "activity_date": "2026-12-21",
                "group_id": "Hostel_Test",
                "created_at": "2026-12-21 10:00:00",
            }
        ]


class DenyAllRateLimiter:
    def allow(self, key: str) -> bool:
        return False

    def reset(self) -> None:
        return None


def test_settings_from_env_and_container():
    cfg = Settings(environment="test", app_version="1.2.0", sqlite_db_path="test_di.db")
    container = build_default_container(cfg)
    assert container.settings.environment == "test"
    assert container.activity_repo.db_path == "test_di.db"


def test_di_override_activity_repository():
    app = create_app()
    app.dependency_overrides[get_activity_repository] = FakeActivityRepository
    client = TestClient(app)

    resp = client.get("/activities/student_di")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_count"] == 1
    assert body["activities"][0]["id"] == 99
    assert body["activities"][0]["kg_co2e"] == 0.648

    ready = client.get("/ready")
    assert ready.json()["checks"]["sqlite"]["ok"] is True


def test_di_override_agent_executor():
    app = create_app()

    async def fake_executor(**kwargs):
        return {
            "reply": "0.648 kg CO2e verified by fake executor.",
            "tool_calls": [],
            "session_id": kwargs["session_id"],
            "user_id": kwargs["user_id"],
            "audit": {"audit_passed": True, "total_checked": 1, "grounded_numbers": ["0.648"]},
        }

    app.dependency_overrides[get_agent_executor] = lambda: fake_executor
    client = TestClient(app)

    resp = client.post("/chat", json={"user_id": "u_di", "session_id": "s_di", "message": "12 km bus"})
    assert resp.status_code == 200
    assert resp.json()["reply"] == "0.648 kg CO2e verified by fake executor."
    assert resp.json()["audit"]["audit_passed"] is True


def test_di_override_rate_limiter_returns_429():
    app = create_app()
    app.dependency_overrides[get_chat_rate_limiter] = DenyAllRateLimiter
    client = TestClient(app)

    resp = client.post("/chat", json={"user_id": "u_lim", "session_id": "s_lim", "message": "hi"})
    assert resp.status_code == 429


def test_di_override_knowledge_ingestor(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "di-secret")
    app = create_app()
    app.dependency_overrides[get_knowledge_ingestor] = lambda: (
        lambda knowledge_dir: {
            "status": "success",
            "files_indexed": 3,
            "chunks_indexed": 9,
            "collection_name": "fake_col",
            "persist_dir": "./fake",
        }
    )
    client = TestClient(app)

    resp = client.post(
        "/knowledge/ingest",
        json={"knowledge_dir": "knowledge"},
        headers={"X-Admin-Token": "di-secret"},
    )
    assert resp.status_code == 200
    assert resp.json()["collection_name"] == "fake_col"
