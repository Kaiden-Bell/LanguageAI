"""Daily recap and warm-up (docs/ROADMAP.md Phase 3).

The recap is read-only: what you studied last time, what you got wrong, what is due. It pays no XP and
does not count for the streak. The warm-up is a short code-checked quiz built from due and weak
words; the first one of each day pays a little XP.
"""

import json
import sqlite3
from datetime import datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import db, progression, rules, user_settings
from ..assessment.load import load_assessment
from ..assessment.feedback import ItemFeedback
from ..deps import CurrentUser, get_db, ready_user
from ..lexicon import bank
from ..practice.compose import NotEnoughMaterial, compose
from ..practice.context import short_gloss
from ..practice.templates import LISTENING_TYPES
from ..schemas import AssessmentOut

router = APIRouter(prefix="/api", tags=["recap"])

RECAP_SESSIONS = 3
RECAP_WORDS = 8


class TodayOut(BaseModel):
    state: Literal["question", "capture", "done"]
    warmup: AssessmentOut | None = None
    # Words to review by the end of tomorrow.
    due_tomorrow: int = 0


class WarmupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    listening: bool = True


def _local_date(ts: str, tz) -> str:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(tz).date().isoformat()


def _entry_brief(conn, row) -> dict:
    s = bank.summary(conn, row)
    out = {k: s[k] for k in ("id", "kind", "headword", "translation", "strength")}
    if s["kind"] == "WORD":
        out["translation"] = short_gloss(s["translation"])  # a chip, not a dictionary entry
    return out


def recap(conn: sqlite3.Connection, user_id: int, now: datetime, tz) -> dict:
    today = now.astimezone(tz).date().isoformat()
    sessions = conn.execute(
        "SELECT id, created_at, activity_type, context_text FROM study_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 50",
        (user_id,),
    ).fetchall()
    warmup_today = progression.xp_earned_count(conn, user_id, "WARMUP", now.astimezone(tz).date()) > 0
    if not sessions:
        return {"empty": True, "warmup_done_today": warmup_today}

    # "Last time" = the most recent day before today you studied, plus anything already logged today.
    # By sessions, not calendar days, so a learner back after a week away still sees their material.
    days = [_local_date(s["created_at"], tz) for s in sessions]
    previous = next((d for d in days if d < today), None)
    since = [s for s, d in zip(sessions, days) if d == today or d == previous]
    if len(since) < RECAP_SESSIONS:
        since = sessions[:RECAP_SESSIONS]  # newest first, so this still includes every session above
    out_sessions = []
    for s in since[:5]:
        terms = conn.execute(
            f"{bank.ENTRY_SELECT} WHERE e.user_id = ? AND e.id IN (SELECT b.bank_entry_id FROM bank_entry_concepts b"
            " JOIN study_terms st ON st.concept_id = b.concept_id WHERE st.study_session_id = ? AND b.role = 'TERM')",
            (user_id, s["id"]),
        ).fetchall()
        out_sessions.append({
            "id": s["id"], "created_at": s["created_at"], "local_date": _local_date(s["created_at"], tz),
            "activity_type": s["activity_type"], "context_text": s["context_text"],
            "entries": [_entry_brief(conn, r) for r in terms],
        })

    stamp = db.utc_timestamp(now)
    usable = "AND COALESCE(l.pos, '') != 'FUNCTION'"
    weak = conn.execute(
        f"{bank.ENTRY_SELECT} WHERE e.user_id = ? AND e.last_outcome IN ('MISS', 'PARTIAL') {usable}"
        " ORDER BY e.last_tested_at DESC LIMIT ?", (user_id, RECAP_WORDS)).fetchall()
    due = conn.execute(
        f"SELECT COUNT(*) FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
        f" WHERE e.user_id = ? AND (e.due_at IS NULL OR e.due_at <= ?) {usable}", (user_id, stamp)).fetchone()[0]
    untested = conn.execute(
        f"SELECT COUNT(*) FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
        f" WHERE e.user_id = ? AND e.hits + e.partials + e.misses = 0 {usable}", (user_id,)).fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM bank_entries WHERE user_id = ?", (user_id,)).fetchone()[0]
    last = conn.execute(
        "SELECT id, kind, graded_at, (SELECT COUNT(*) FROM assessment_items i WHERE i.assessment_id = a.id) AS total"
        " FROM assessments a WHERE user_id = ? AND status = 'GRADED' ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    last_quiz = None
    if last:
        correct = 0
        for r in conn.execute("SELECT feedback_json FROM assessment_items WHERE assessment_id = ?", (last["id"],)):
            correct += bool(r["feedback_json"]) and ItemFeedback.model_validate_json(r["feedback_json"]).correct
        last_quiz = {"id": last["id"], "kind": last["kind"], "graded_at": last["graded_at"],
                     "correct": correct, "total": last["total"]}
    streak = progression.progress(conn, user_id, now, tz)["streak"]
    return {
        "empty": False,
        "previous_day": previous,
        "sessions": out_sessions,
        "weak": [_entry_brief(conn, r) for r in weak],
        "due_count": due,
        "untested_count": untested,
        "bank_size": total,
        "last_quiz": last_quiz,
        "streak": streak,
        "warmup_done_today": warmup_today,
        "warmup_items": user_settings.load(conn, user_id).warmup_items,
    }


@router.get("/recap")
def get_recap(request: Request, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    return recap(conn, user.id, datetime.now(timezone.utc), request.app.state.settings.tz)


def _unfinished(conn: sqlite3.Connection, user_id: int, listening: bool, now: datetime, tz) -> int | None:
    """Today's open warm-up, if it can carry on here. One with no answers yet is only kept while nothing it
    was built from has changed, so a sentence logged this afternoon can still open today's."""
    row = conn.execute(
        "SELECT id, created_at FROM assessments WHERE user_id = ? AND kind = 'WARMUP' AND status = 'GENERATED'"
        " ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    if row is None or _local_date(row["created_at"], tz) != now.astimezone(tz).date().isoformat():
        return None
    items = conn.execute("SELECT item_type, response_text, payload_json, bank_entry_id FROM assessment_items"
                         " WHERE assessment_id = ?", (row["id"],)).fetchall()
    if not listening and any(i["item_type"] in LISTENING_TYPES and i["response_text"] is None for i in items):
        return None
    if any(i["response_text"] is not None for i in items):
        return row["id"]
    changed = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM study_sessions WHERE user_id = :u AND created_at > :at)"
        " OR EXISTS (SELECT 1 FROM bank_entries WHERE user_id = :u AND created_at > :at)"
        " OR EXISTS (SELECT 1 FROM user_settings WHERE user_id = :u AND updated_at > :at)",
        {"u": user_id, "at": row["created_at"]}).fetchone()[0]
    saved = [p["saved"]["session_id"] for i in items if "saved" in (p := json.loads(i["payload_json"] or "{}"))]
    kept = conn.execute(f"SELECT COUNT(*) FROM study_sessions WHERE id IN ({','.join('?' * len(set(saved)))})",
                        list(set(saved))).fetchone()[0]
    if changed or kept < len(set(saved)) or any(i["bank_entry_id"] is None for i in items):
        return None
    return row["id"]


def _warmup(conn: sqlite3.Connection, verbs, user_id: int, listening: bool, now: datetime, tz) -> AssessmentOut:
    """Always code-checked (no free sentences), so it works with the model down."""
    prefs = user_settings.load(conn, user_id)
    listening = listening and prefs.listening
    assessment_id = _unfinished(conn, user_id, listening, now, tz) or compose(
        conn, verbs, user_id, kind="WARMUP", focus="MIXED", listening=listening, model_ok=False, n=prefs.warmup_items)
    return load_assessment(conn, user_id, assessment_id)


@router.post("/warmups", status_code=201, response_model=AssessmentOut)
def create_warmup(
    request: Request,
    body: WarmupIn | None = Body(None),
    user: CurrentUser = Depends(ready_user),
    conn=Depends(get_db),
):
    """Today's unfinished warm-up, or a new one."""
    state = request.app.state
    try:
        return _warmup(conn, state.verbs, user.id, (body or WarmupIn()).listening, datetime.now(timezone.utc), state.settings.tz)
    except NotEnoughMaterial as exc:
        raise HTTPException(409, str(exc))


@router.post("/today", response_model=TodayOut)
def today(
    request: Request,
    body: WarmupIn | None = Body(None),
    user: CurrentUser = Depends(ready_user),
    conn=Depends(get_db),
):
    """What the home screen opens on: a warm-up question, a line to save a first word, or the finished day.
    A POST because it builds the warm-up when there is none to carry on with."""
    now, tz = datetime.now(timezone.utc), request.app.state.settings.tz
    day = now.astimezone(tz).date()
    last = conn.execute(
        "SELECT id, graded_at FROM assessments WHERE user_id = ? AND kind = 'WARMUP' AND status = 'GRADED'"
        " ORDER BY graded_at DESC, id DESC LIMIT 1", (user.id,)).fetchone()
    if last and _local_date(last["graded_at"], tz) == day.isoformat():
        end = datetime.combine(day + timedelta(days=2), time(), tz)
        due = conn.execute(
            "SELECT COUNT(*) FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
            " WHERE e.user_id = ? AND e.due_at < ? AND COALESCE(l.pos, '') != 'FUNCTION'",
            (user.id, db.utc_timestamp(end))).fetchone()[0]
        return TodayOut(state="done", warmup=load_assessment(conn, user.id, last["id"]), due_tomorrow=due)
    try:
        warmup = _warmup(conn, request.app.state.verbs, user.id, (body or WarmupIn()).listening, now, tz)
    except NotEnoughMaterial:
        return TodayOut(state="capture")
    return TodayOut(state="question", warmup=warmup)
