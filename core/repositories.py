"""Concrete SQLite repository implementing ActivityRepository and TelemetrySink ports.

Uses WAL mode, foreign keys, busy timeouts, composite indexes, and deterministic
connection cleanup via context managers.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.storage import (
    DEFAULT_DB_PATH,
    check_db_health,
    get_activities,
    get_eval_telemetry,
    init_db,
    log_activity,
    log_eval_telemetry,
    register_user,
)


class SQLiteActivityRepository:
    """SQLite-backed adapter satisfying ActivityRepository and TelemetrySink protocols."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self._db_path = db_path

    @property
    def db_path(self) -> str:
        return self._db_path

    def init_schema(self, create_indexes: bool = True) -> None:
        init_db(db_path=self._db_path, create_indexes=create_indexes)

    def check_health(self) -> Dict[str, Any]:
        return check_db_health(db_path=self._db_path)

    def register_user(
        self,
        user_id: str,
        name: Optional[str] = None,
        group_id: str = "campus_general",
    ) -> Dict[str, Any]:
        return register_user(
            user_id=user_id,
            name=name,
            group_id=group_id,
            db_path=self._db_path,
        )

    def log_activity(
        self,
        user_id: str,
        category: str,
        details: Dict[str, Any],
        kg_co2e: float,
        activity_date: Optional[str] = None,
        group_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return log_activity(
            user_id=user_id,
            category=category,
            details=details,
            kg_co2e=kg_co2e,
            activity_date=activity_date,
            group_id=group_id,
            db_path=self._db_path,
        )

    def get_activities(
        self,
        user_id: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        return get_activities(
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            category=category,
            limit=limit,
            db_path=self._db_path,
        )

    def record_turn(self, **kwargs: Any) -> int:
        kwargs.setdefault("db_path", self._db_path)
        return log_eval_telemetry(**kwargs)

    def get_recent(self, limit: int = 100) -> List[Dict[str, Any]]:
        return get_eval_telemetry(limit=limit, db_path=self._db_path)
