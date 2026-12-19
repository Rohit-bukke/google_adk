"""Strict Pydantic v2 request and response models for Carbon Coach API."""

from typing import Dict, Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: str = Field(
        default="default_user",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_.\-@]+$",
        description="Unique identifier for the user.",
    )
    session_id: str = Field(
        default="default_session",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_.\-]+$",
        description="Conversation session ID.",
    )
    message: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="User's natural language input.",
    )
    language: Optional[str] = Field(
        default="en",
        pattern=r"^(en|te|hi|telugu|hindi)$",
        description="Preferred response language ('en', 'te', 'hi').",
    )
    group_id: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_.\- ]+$",
        description="Hostel or department group identifier.",
    )


class ToolCallTrace(BaseModel):
    name: str = Field(..., description="Executed tool name.")
    args: Dict[str, Any] = Field(default_factory=dict, description="Arguments supplied to the tool.")
    result: Dict[str, Any] = Field(default_factory=dict, description="Structured result returned by the tool.")
    latency_ms: Optional[float] = Field(default=None, ge=0.0, description="Tool execution latency in milliseconds.")


class AuditReport(BaseModel):
    audit_passed: bool
    extracted_numbers: List[str] = Field(default_factory=list)
    grounded_numbers: List[str] = Field(default_factory=list)
    ungrounded_numbers: List[str] = Field(default_factory=list)
    found_numbers: List[str] = Field(default_factory=list)
    flagged_numbers: List[str] = Field(default_factory=list)
    total_checked: int = 0
    audit_latency_ms: float = 0.0
    first_pass_audit_passed: Optional[bool] = None
    repair_triggered: bool = False
    post_repair_grounded: Optional[bool] = None
    notes: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str = Field(..., description="Assistant's reply text.")
    tool_calls: List[ToolCallTrace] = Field(default_factory=list, description="Audit trace of tools executed.")
    session_id: str = Field(..., description="Active session ID.")
    user_id: str = Field(..., description="User ID.")
    audit: Optional[AuditReport] = Field(default=None, description="Number auditor validation report.")


class ActivityItem(BaseModel):
    id: int
    user_id: str
    category: str
    details: Dict[str, Any]
    kg_co2e: float
    activity_date: str
    group_id: Optional[str] = None
    created_at: Optional[str] = None


class ActivitiesListResponse(BaseModel):
    status: str
    user_id: str
    total_count: int = Field(..., ge=0)
    activities: List[ActivityItem]


class BenchmarkDetail(BaseModel):
    benchmark_kg_co2e: float
    difference_kg_co2e: float
    label: str
    source: str


class SummaryResponse(BaseModel):
    status: str
    user_id: str
    period: str
    date_range: Dict[str, Optional[str]]
    total_kg_co2e: float
    by_category: Dict[str, float]
    top_category: Optional[str] = None
    previous_period_kg_co2e: Optional[float] = None
    change_vs_previous_pct: Optional[float] = None
    benchmark: BenchmarkDetail


class LeaderboardRankItem(BaseModel):
    rank: int = Field(..., ge=1)
    group_name: str
    total_emissions_kg: float
    active_members: int = Field(..., ge=1)
    per_capita_kg_co2e: float
    total_activities: int = Field(..., ge=0)


class LeaderboardResponse(BaseModel):
    status: str
    period: str
    date_range: Dict[str, Optional[str]]
    leaderboard: List[LeaderboardRankItem]
    metric: str


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    knowledge_dir: Optional[str] = Field(
        default="knowledge",
        min_length=1,
        max_length=256,
        description="Relative directory path containing markdown docs.",
    )

    @field_validator("knowledge_dir")
    @classmethod
    def validate_safe_knowledge_dir(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        normalized = value.replace("\\", "/")
        if normalized.startswith("/") or ".." in normalized.split("/"):
            raise ValueError("knowledge_dir must be a safe relative path without directory traversal.")
        return value


class IngestResponse(BaseModel):
    status: str
    files_indexed: int = Field(..., ge=0)
    chunks_indexed: int = Field(..., ge=0)
    collection_name: str
    persist_dir: str


class HealthResponse(BaseModel):
    status: str
    version: str
    agent_mode: str
    storage: str
    gemini_key_configured: bool


class ReadyCheckDetail(BaseModel):
    ok: bool
    detail: Optional[str] = None


class ReadyResponse(BaseModel):
    status: str
    checks: Dict[str, ReadyCheckDetail]


class ErrorResponse(BaseModel):
    error: str
    detail: Any
    request_id: Optional[str] = None
