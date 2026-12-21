"""Protocol interfaces (ports) for clean dependency inversion.

Decouples FastAPI routes and domain logic from concrete storage, rate-limiting,
and agent-execution implementations so components can be swapped or faked in tests.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Protocol


class ActivityRepository(Protocol):
    """Port for persisting and querying user profiles and carbon activities."""

    @property
    def db_path(self) -> str: ...

    def init_schema(self, create_indexes: bool = True) -> None: ...

    def check_health(self) -> Dict[str, Any]: ...

    def register_user(
        self,
        user_id: str,
        name: Optional[str] = None,
        group_id: str = "campus_general",
    ) -> Dict[str, Any]: ...

    def log_activity(
        self,
        user_id: str,
        category: str,
        details: Dict[str, Any],
        kg_co2e: float,
        activity_date: Optional[str] = None,
        group_id: Optional[str] = None,
    ) -> Dict[str, Any]: ...

    def get_activities(
        self,
        user_id: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]: ...


class TelemetrySink(Protocol):
    """Port for recording and inspecting per-turn agent observability telemetry."""

    def record_turn(self, **kwargs: Any) -> int: ...

    def get_recent(self, limit: int = 100) -> List[Dict[str, Any]]: ...


class RateLimiter(Protocol):
    """Port for request rate limiting (in-memory locally, Redis in distributed prod)."""

    def allow(self, key: str) -> bool: ...

    def reset(self) -> None: ...


class AgentExecutor(Protocol):
    """Port for executing a single conversational turn through the ADK runtime."""

    async def __call__(
        self,
        user_id: str,
        session_id: str,
        message: str,
        language: str = "en",
        group_id: Optional[str] = None,
        request_id: Optional[str] = None,
        db_path: Optional[str] = None,
    ) -> Dict[str, Any]: ...


class KnowledgeIngestor(Protocol):
    """Port for ingesting markdown knowledge files into the vector index."""

    def __call__(self, knowledge_dir: str) -> Dict[str, Any]: ...
