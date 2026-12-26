"""What the home screen opens on, and the daily warm-up (docs/ROADMAP.md Phase 3).

The warm-up is a short code-checked quiz built from due and weak words; the first one of each day pays
a little XP.
"""

import json
import sqlite3
from datetime import datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .. import db, user_settings
from ..assessment.load import load_assessment
from ..deps import CurrentUser, get_db, ready_user
from ..practice.compose import NotEnoughMaterial, compose
from ..practice.templates import LISTENING_TYPES
from ..schemas import AssessmentOut

router = APIRouter(prefix="/api", tags=["today"])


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
