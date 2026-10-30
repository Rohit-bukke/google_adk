"""Strict Pydantic request and response models for Carbon Coach API."""

from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    user_id: str = Field(default="default_user", description="Unique identifier for the user.")
    session_id: str = Field(default="default_session", description="Conversation session ID.")
    message: str = Field(..., min_length=1, description="User's natural language input.")
    language: Optional[str] = Field(default="en", description="Preferred response language ('en', 'te', 'hi').")
    group_id: Optional[str] = Field(default=None, description="Hostel or department group identifier.")


class ToolCallTrace(BaseModel):
    name: str = Field(..., description="Executed tool name.")
    args: Dict[str, Any] = Field(default_factory=dict, description="Arguments supplied to the tool.")
    result: Dict[str, Any] = Field(default_factory=dict, description="Structured result returned by the tool.")


class ChatResponse(BaseModel):
    reply: str = Field(..., description="Assistant's reply text.")
    tool_calls: List[ToolCallTrace] = Field(default_factory=list, description="Audit trace of tools executed.")
    session_id: str = Field(..., description="Active session ID.")
    user_id: str = Field(..., description="User ID.")
    audit: Optional[Dict[str, Any]] = Field(default=None, description="Number auditor validation report.")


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
    total_count: int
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
    rank: int
    group_name: str
    total_emissions_kg: float
    active_members: int
    per_capita_kg_co2e: float
    total_activities: int


class LeaderboardResponse(BaseModel):
    status: str
    period: str
    date_range: Dict[str, Optional[str]]
    leaderboard: List[LeaderboardRankItem]
    metric: str


class IngestRequest(BaseModel):
    knowledge_dir: Optional[str] = Field(default="knowledge", description="Directory path containing markdown docs.")


class IngestResponse(BaseModel):
    status: str
    files_indexed: int
    chunks_indexed: int
    collection_name: str
    persist_dir: str


class HealthResponse(BaseModel):
    status: str
    version: str
    agent_mode: str
    storage: str
    gemini_key_configured: bool
