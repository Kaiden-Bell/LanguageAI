"""Read-only activity trends and lifetime rank milestones for one learner."""

import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import progression, rules
from .schemas import AnalyticsOut, AnalyticsPeriod, AnalyticsPoint, AnalyticsSummary, RankMilestone


def _milestones(conn: sqlite3.Connection, user_id: int, held_min: int, tz: ZoneInfo) -> list[RankMilestone]:
    # Grandfathered passes record the migration time, not a promotion date.
    promotions = {
        name: datetime.fromisoformat(stamp).astimezone(tz).date()
        for name, stamp in conn.execute(
            "SELECT rank_name, passed_at FROM boss_passes WHERE user_id = ? AND grandfathered = 0", (user_id,)
        )
    }
    return [
        RankMilestone(name=name, min_xp=minimum, earned=minimum <= held_min, promoted_on=promotions.get(name))
        for minimum, name in rules.RANKS
    ]


def report(conn: sqlite3.Connection, user_id: int, period: AnalyticsPeriod, now: datetime, tz: ZoneInfo) -> AnalyticsOut:
    today = now.astimezone(tz).date()
    monthly = period == "all"
    first = date.min if monthly else today - timedelta(days=6 if period == "7d" else 29)
    points: dict[date, AnalyticsPoint] = {}

    def point(day: date) -> AnalyticsPoint:
        # After a timezone change an award's original local day may be ahead of today. Daily windows
        # count it today rather than drop it; all time keeps its month.
        key = day.replace(day=1) if monthly else min(day, today)
        if key not in points:
            points[key] = AnalyticsPoint(start=key)
        return points[key]

    # Use each award's original local day, including after a timezone setting change.
    for day, xp in conn.execute(
        "SELECT local_date, SUM(awarded_xp) FROM xp_events WHERE user_id = ? AND local_date >= ?"
        " GROUP BY local_date", (user_id, first.isoformat())
    ):
        point(date.fromisoformat(day)).xp += xp

    # A session belongs to the same day as its XP award, so both charts agree after a timezone
    # change. A session with no award falls back to its timestamp in the current timezone.
    sessions = 0
    for stamp, minutes, award_day in conn.execute(
        "SELECT COALESCE(s.completed_at, s.created_at), s.duration_minutes, NULLIF(x.local_date, '')"
        " FROM study_sessions s LEFT JOIN xp_events x"
        " ON x.user_id = s.user_id AND x.source_type = 'STUDY_SESSION' AND x.source_id = s.id"
        " WHERE s.user_id = ?", (user_id,)
    ):
        day = date.fromisoformat(award_day) if award_day else datetime.fromisoformat(stamp).astimezone(tz).date()
        if day >= first:
            point(day).study_minutes += minutes
            sessions += 1

    # Keep inactive days/months on the axis. An empty lifetime has no first month.
    series = []
    day = min(points, default=None) if monthly else first
    end = max(today, max(points, default=today))  # Only all time can have a month past today's.
    while day is not None and day <= end:
        series.append(point(day))
        day = (day + timedelta(days=32)).replace(day=1) if monthly else day + timedelta(days=1)

    minutes = sum(p.study_minutes for p in series)
    progress = progression.progress(conn, user_id, now, tz)
    return AnalyticsOut(
        period=period,
        summary=AnalyticsSummary(xp=sum(p.xp for p in series), study_minutes=minutes, sessions=sessions,
                                 average_minutes=minutes / sessions if sessions else None),
        series=series,
        progress=progress,
        milestones=_milestones(conn, user_id, progress["rank"]["min_xp"], tz),
    )
