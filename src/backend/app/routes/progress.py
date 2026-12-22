from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from .. import analytics, progression
from ..deps import CurrentUser, get_db, ready_user
from ..practice import skills
from ..schemas import AnalyticsOut, AnalyticsPeriod, ProgressOut

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("", response_model=ProgressOut)
def get_progress(request: Request, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    return progression.progress(conn, user.id, datetime.now(timezone.utc), request.app.state.settings.tz)


@router.get("/skills")
def get_skills(user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    """Per-skill estimates from your own answers (docs/ROADMAP.md Phase 4)."""
    return skills.profile(conn, user.id)


@router.get("/analytics", response_model=AnalyticsOut)
def get_analytics(request: Request, period: AnalyticsPeriod = "30d", user: CurrentUser = Depends(ready_user),
                  conn=Depends(get_db)):
    # Keep the charts and current rank on one snapshot if background grading finishes mid-request.
    with conn:
        conn.execute("BEGIN")
        return analytics.report(conn, user.id, period, datetime.now(timezone.utc), request.app.state.settings.tz)
