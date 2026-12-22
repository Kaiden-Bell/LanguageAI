from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import analytics, db, progression, rules
from conftest import BOOTSTRAP_PASSWORD, sign_in
from test_progress_api import log

URL = "/api/progress/analytics"
TZ = ZoneInfo("America/Chicago")
NOW = datetime(2026, 3, 16, 4, 15, tzinfo=timezone.utc)  # March 15 locally, after the DST change


def add_session(conn, when, minutes, user_id=1):
    stamp = db.utc_timestamp(when)
    with conn:
        session_id = conn.execute(
            "INSERT INTO study_sessions (user_id, language_code, mode, activity_type, duration_minutes,"
            " context_text, created_at, completed_at) VALUES (?, 'es', 'SELF_STUDY', 'SPEAKING', ?, 'chat', ?, ?)",
            (user_id, minutes, stamp, stamp),
        ).lastrowid
        progression.award_xp(conn, user_id, "STUDY_SESSION", session_id, progression.session_base_xp(minutes), when, TZ)


def test_analytics_requires_ready_user(client):
    assert client.get(URL).status_code == 401
    sign_in(client, BOOTSTRAP_PASSWORD)
    assert client.get(URL).status_code == 403


def test_empty_periods_and_invalid_input(authed):
    body = authed.get(URL).json()
    assert body["period"] == "30d"
    assert body["summary"] == {"xp": 0, "study_minutes": 0, "sessions": 0, "average_minutes": None}
    assert len(body["series"]) == 30
    assert body["series"][-1]["start"] == body["progress"]["today"]["date"]
    assert authed.get(URL, params={"period": "all"}).json()["series"] == []
    assert authed.get(URL, params={"period": "week"}).status_code == 422


@pytest.mark.parametrize("period, days", [("7d", 7), ("30d", 30)])
def test_local_calendar_boundaries_and_inactive_days(authed, raw_db, period, days):
    first = date(2026, 3, 15) - timedelta(days=days - 1)
    start = datetime.combine(first, datetime.min.time(), TZ).astimezone(timezone.utc)
    add_session(raw_db, start - timedelta(seconds=1), 100)
    add_session(raw_db, start, 12)
    add_session(raw_db, NOW, 21)
    report = analytics.report(raw_db, 1, period, NOW, TZ)
    assert report.summary.sessions == 2 and report.summary.average_minutes == 16.5
    assert report.summary.study_minutes == 33 and report.summary.xp == 46
    assert len(report.series) == days and report.series[0].start == first
    assert report.series[-1].start == date(2026, 3, 15)
    assert [p.study_minutes for p in report.series] == [12] + [0] * (days - 2) + [21]
    assert sum(p.xp for p in report.series) == report.summary.xp
    assert report.progress.total_xp == 91


def test_monthly_history_and_user_isolation(authed, raw_db):
    add_session(raw_db, datetime(2026, 1, 1, 1, tzinfo=timezone.utc), 50)  # Dec 31 locally
    add_session(raw_db, NOW - timedelta(days=1), 25)
    add_session(raw_db, NOW, 10)
    with raw_db:
        other = raw_db.execute("INSERT INTO users (username, password_hash) VALUES ('other', 'x')").lastrowid
        raw_db.execute("INSERT INTO boss_passes (user_id, rank_name) VALUES (?, ?)", (other, rules.RANKS[1][1]))
    add_session(raw_db, NOW, 90, other)
    report = analytics.report(raw_db, 1, "all", NOW, TZ)
    assert [(p.start.isoformat(), p.study_minutes, p.xp) for p in report.series] == [
        ("2025-12-01", 50, 40), ("2026-01-01", 0, 0), ("2026-02-01", 0, 0), ("2026-03-01", 35, 47),
    ]
    assert report.summary.sessions == 3
    assert report.summary.xp == report.progress.total_xp == 87
    assert not report.milestones[1].earned and report.milestones[1].promoted_on is None


def test_all_time_includes_awards_across_a_timezone_change(authed, raw_db):
    when = datetime(2026, 4, 1, 1, tzinfo=timezone.utc)  # Still March in Chicago
    with raw_db:
        progression.award_xp(raw_db, 1, "ASSESSMENT", 1, 15, when, ZoneInfo("UTC"))
    report = analytics.report(raw_db, 1, "all", when, TZ)
    assert report.series[0].start == date(2026, 4, 1)
    assert report.summary.xp == report.progress.total_xp == 15
    assert report.summary.study_minutes == 0 and report.summary.average_minutes is None


def test_trend_uses_streak_adjusted_awards_without_creating_new_events(authed, raw_db):
    for days in (2, 1, 0):
        add_session(raw_db, NOW - timedelta(days=days), 30)
    before = raw_db.total_changes
    report = analytics.report(raw_db, 1, "7d", NOW, TZ)
    assert [p.xp for p in report.series[-3:]] == [30, 30, 32]
    assert report.summary.xp == 92
    assert raw_db.total_changes == before


def test_awarded_xp_from_every_source_and_pending_boss(authed, raw_db):
    for _ in range(5):
        log(authed, 30)
    now = datetime.now(timezone.utc)
    with raw_db:
        for kind, base in [("ASSESSMENT", 15), ("WARMUP", 8), ("BOSS", 5)]:
            progression.award_xp(raw_db, 1, kind, 1, base, now, ZoneInfo("UTC"))
    body = authed.get(URL, params={"period": "7d"}).json()
    assert body["summary"] == {"xp": 128, "study_minutes": 150, "sessions": 5, "average_minutes": 30}
    assert body["progress"] == authed.get("/api/progress").json()
    assert body["progress"]["xp_to_next"] == 0 and body["progress"]["boss"]["rank"] == rules.RANKS[1][1]
    assert [m["earned"] for m in body["milestones"]] == [True, False, False, False, False, False]


def test_session_deletion_keeps_earned_rank_and_skips_grandfathered_dates(authed, raw_db):
    session = log(authed, 45)
    with raw_db:
        for index, (_, name) in enumerate(rules.RANKS[1:], start=1):
            raw_db.execute("INSERT INTO boss_passes (user_id, rank_name, passed_at, grandfathered) VALUES (1, ?, ?, ?)",
                           (name, db.utc_timestamp(NOW), int(index == 1)))
    assert authed.delete(f"/api/study-sessions/{session['id']}").status_code == 200
    body = authed.get(URL, params={"period": "all"}).json()
    assert body["summary"]["xp"] == body["summary"]["study_minutes"] == body["summary"]["sessions"] == 0
    assert body["progress"]["next_rank"] is None and body["progress"]["xp_to_next"] is None
    assert all(m["earned"] for m in body["milestones"])
    assert body["milestones"][1]["promoted_on"] is None
    assert body["milestones"][-1]["promoted_on"] == "2026-03-16"
    assert analytics.report(raw_db, 1, "7d", NOW, TZ).milestones[-1].promoted_on == date(2026, 3, 15)


def test_daily_views_follow_each_award_day_after_a_timezone_change(authed, raw_db):
    def logged(when, minutes, award_tz):
        stamp = db.utc_timestamp(when)
        with raw_db:
            session_id = raw_db.execute(
                "INSERT INTO study_sessions (user_id, language_code, mode, activity_type, duration_minutes,"
                " context_text, created_at, completed_at) VALUES (1, 'es', 'SELF_STUDY', 'SPEAKING', ?, 'chat', ?, ?)",
                (minutes, stamp, stamp),
            ).lastrowid
            progression.award_xp(raw_db, 1, "STUDY_SESSION", session_id, progression.session_base_xp(minutes),
                                 when, award_tz)

    # Awarded under Tokyo time: already March 16 there, so a day ahead of Chicago's today.
    logged(NOW, 20, ZoneInfo("Asia/Tokyo"))
    # Awarded under UTC on March 9, but still March 8 in Chicago: the first day of the 7-day window.
    first = datetime.combine(date(2026, 3, 9), datetime.min.time(), TZ).astimezone(timezone.utc)
    logged(first - timedelta(seconds=1), 15, ZoneInfo("UTC"))

    report = analytics.report(raw_db, 1, "7d", NOW, TZ)
    assert report.series[0].start == date(2026, 3, 9) and report.series[-1].start == date(2026, 3, 15)
    assert (report.series[0].study_minutes, report.series[-1].study_minutes) == (15, 20)
    assert report.series[0].xp > 0 and report.series[-1].xp > 0
    assert report.summary.sessions == 2 and report.summary.study_minutes == 35
    assert report.summary.xp == report.progress.total_xp


def test_sessions_without_an_award_use_their_timestamp_in_the_current_timezone(authed, raw_db):
    first = datetime.combine(date(2026, 3, 9), datetime.min.time(), TZ).astimezone(timezone.utc)
    for when, minutes in [(first - timedelta(seconds=1), 40), (first, 12), (NOW, 20)]:
        add_session(raw_db, when, minutes)
    with raw_db:
        raw_db.execute("DELETE FROM xp_events")
    report = analytics.report(raw_db, 1, "7d", NOW, TZ)
    assert [p.study_minutes for p in report.series] == [12, 0, 0, 0, 0, 0, 20]
    assert report.summary.sessions == 2 and report.summary.xp == 0
    assert analytics.report(raw_db, 1, "all", NOW, TZ).summary.sessions == 3


def test_a_pass_above_a_missing_one_has_no_promotion_date(authed, raw_db):
    with raw_db:
        raw_db.execute("INSERT INTO boss_passes (user_id, rank_name, passed_at) VALUES (1, ?, ?)",
                       (rules.RANKS[2][1], db.utc_timestamp(NOW)))
    milestone = analytics.report(raw_db, 1, "all", NOW, TZ).milestones[2]
    assert not milestone.earned and milestone.promoted_on is None
