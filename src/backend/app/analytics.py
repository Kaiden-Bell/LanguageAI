"""Read-only activity trends and lifetime rank milestones for one learner."""

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db, progression, rules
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
        # A pass above a missing one is not held yet, so its date stays hidden until the gap closes.
        RankMilestone(name=name, min_xp=minimum, earned=minimum <= held_min,
                      promoted_on=promotions.get(name) if minimum <= held_min else None)
        for minimum, name in rules.RANKS
    ]


def _xp_by_day(conn: sqlite3.Connection, user_id: int, first: date | None) -> list[tuple[date, int]]:
    """XP per original local award day, unaffected by later timezone changes. No first day means all time."""
    query = "SELECT local_date, SUM(awarded_xp) FROM xp_events WHERE user_id = ? AND local_date != ''"
    params: list = [user_id]
    if first:
        query += " AND local_date >= ?"
        params.append(first.isoformat())
    return [(date.fromisoformat(day), xp) for day, xp in conn.execute(query + " GROUP BY local_date", params)]


def _sessions(conn: sqlite3.Connection, user_id: int, first: date | None, tz: ZoneInfo) -> list[tuple[date, int]]:
    """(local day, minutes) per study session. No first day means all time.

    A session belongs to the same day as its XP award, so both charts agree after a timezone change.
    A session with no award falls back to its timestamp in the current timezone.
    """
    query = (
        "SELECT COALESCE(s.completed_at, s.created_at) AS stamp, s.duration_minutes,"
        " NULLIF(x.local_date, '') AS award_day"
        " FROM study_sessions s LEFT JOIN xp_events x"
        " ON x.user_id = s.user_id AND x.source_type = 'STUDY_SESSION' AND x.source_id = s.id"
        " WHERE s.user_id = ?"
    )
    params: list = [user_id]
    if first:
        query += " AND CASE WHEN award_day IS NOT NULL THEN award_day >= ? ELSE stamp >= ? END"
        midnight = datetime.combine(first, time.min, tz).astimezone(timezone.utc)
        params += [first.isoformat(), db.utc_timestamp(midnight)]
    return [
        (date.fromisoformat(award_day) if award_day else datetime.fromisoformat(stamp).astimezone(tz).date(), minutes)
        for stamp, minutes, award_day in conn.execute(query, params)
    ]


def _fill(points: list[AnalyticsPoint], xp: Iterable[tuple[date, int]],
          sessions: Iterable[tuple[date, int]]) -> list[AnalyticsPoint]:
    by_start = {p.start: p for p in points}
    for start, amount in xp:
        by_start[start].xp += amount
    for start, minutes in sessions:
        by_start[start].study_minutes += minutes
    return points


def _daily_series(xp: list[tuple[date, int]], sessions: list[tuple[date, int]],
                  first: date, today: date) -> list[AnalyticsPoint]:
    # After a timezone change an award's original local day may be ahead of today. Count it today
    # rather than drop it.
    points = [AnalyticsPoint(start=first + timedelta(days=n)) for n in range((today - first).days + 1)]
    return _fill(points, ((min(day, today), n) for day, n in xp), ((min(day, today), n) for day, n in sessions))


def _monthly_series(xp: list[tuple[date, int]], sessions: list[tuple[date, int]], today: date) -> list[AnalyticsPoint]:
    days = [day for day, _ in xp + sessions]
    if not days:
        return []  # An empty lifetime has no first month.
    # The last month can be past today's after a timezone change.
    month, end = min(days).replace(day=1), max(today, *days)
    points = []
    while month <= end:
        points.append(AnalyticsPoint(start=month))
        month = (month + timedelta(days=32)).replace(day=1)
    return _fill(points, ((day.replace(day=1), n) for day, n in xp), ((day.replace(day=1), n) for day, n in sessions))


def report(conn: sqlite3.Connection, user_id: int, period: AnalyticsPeriod, now: datetime, tz: ZoneInfo) -> AnalyticsOut:
    today = now.astimezone(tz).date()
    first = None if period == "all" else today - timedelta(days=6 if period == "7d" else 29)
    xp = _xp_by_day(conn, user_id, first)
    sessions = _sessions(conn, user_id, first, tz)
    series = _daily_series(xp, sessions, first, today) if first else _monthly_series(xp, sessions, today)

    minutes = sum(p.study_minutes for p in series)
    progress = progression.progress(conn, user_id, now, tz)
    return AnalyticsOut(
        period=period,
        summary=AnalyticsSummary(xp=sum(p.xp for p in series), study_minutes=minutes, sessions=len(sessions),
                                 average_minutes=minutes / len(sessions) if sessions else None),
        series=series,
        progress=progress,
        milestones=_milestones(conn, user_id, progress["rank"]["min_xp"], tz),
    )
