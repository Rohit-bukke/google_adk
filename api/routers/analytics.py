"""Analytics, activity history, and campus leaderboard routes using DI."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.dependencies import get_activity_repository
from api.schemas import ActivitiesListResponse, LeaderboardResponse, SummaryResponse
from core.analytics import get_leaderboard, get_summary
from core.ports import ActivityRepository

router = APIRouter()


@router.get("/summary/{user_id}", response_model=SummaryResponse, tags=["Analytics & Memory"])
def get_user_summary(
    user_id: str,
    period: str = Query(default="week", pattern="^(today|week|month|all)$"),
    repo: ActivityRepository = Depends(get_activity_repository),
):
    """Retrieves categorical emissions total, top emitter, period change, and benchmark comparison."""
    try:
        return get_summary(user_id=user_id, period=period, db_path=repo.db_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get(
    "/activities/{user_id}",
    response_model=ActivitiesListResponse,
    tags=["Analytics & Memory"],
)
def get_user_activities(
    user_id: str,
    category: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=200),
    repo: ActivityRepository = Depends(get_activity_repository),
) -> ActivitiesListResponse:
    """Retrieves raw logged activities for a user, surviving server restarts."""
    try:
        acts = repo.get_activities(user_id=user_id, category=category, limit=limit)
        return ActivitiesListResponse(
            status="success",
            user_id=user_id,
            total_count=len(acts),
            activities=acts,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/leaderboard", response_model=LeaderboardResponse, tags=["Campus Leaderboard"])
def get_campus_leaderboard(
    group_by: str = Query(default="hostel", description="Group category ('hostel', 'department')"),
    period: str = Query(default="week", pattern="^(today|week|month|all)$"),
    repo: ActivityRepository = Depends(get_activity_repository),
):
    """Returns per-capita campus leaderboard ranked by lowest emissions per member."""
    try:
        return get_leaderboard(group_by=group_by, period=period, db_path=repo.db_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
