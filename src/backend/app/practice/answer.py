"""Checking one answered item without the model, and recording answers one at a time."""

import json
import sqlite3
from datetime import datetime

from .. import db
from . import check, speaking
from .templates import SPEAKING_TYPES


def evaluate(item: sqlite3.Row, response: str) -> dict:
    """The same shape the model grader produces: {"feedback", "evidence"}, plus the answer to show."""
    key = json.loads(item["answer_json"])
    token = json.loads(item["expected_criteria_json"])["concepts"][0]["token"]
    kind, accept, display = key["check"], key["accept"], key["display"]
    note = None
    if kind == "speech":
        outcome = "MISS"  # only a recording can answer it; typed text never counts
    elif kind == "choice":
        outcome = check.choice(response, accept)
    elif kind == "order":
        outcome, note = check.order(response, accept[0])
    elif kind == "dictation":
        outcome, note = check.dictation(response, accept[0])
    else:
        outcome, note = check.typed(response, accept)

    explain = key.get("explain")
    if outcome == "HIT":
        feedback = "Correct." if note != "accents" else f"Correct. Mind the accents: “{display}”."
    elif outcome == "PARTIAL" and note == "accents":
        feedback = f"Almost: only the accents are off. It is “{display}”."
    elif outcome == "PARTIAL":
        feedback = f"Close: you got {note}. It was “{display}”."
    elif item["item_type"] == "TRANSLATION_TF":
        feedback = f"It is {display.lower()}."
    else:
        feedback = f"The answer is “{display}”."
    if explain and (outcome != "HIT" or item["skill"] == "GRAMMAR"):
        feedback = f"{feedback} {explain}"
    return {
        "feedback": feedback,
        "evidence": [{"concept_token": token, "outcome": outcome,
                      "issue": "none" if outcome == "HIT" else (note or "wrong")}],
        "answer": display,
    }


class Closed(Exception):
    """The quiz no longer takes answers."""


class NeedsRecording(Exception):
    """A speaking question is answered by recording (or skipped), never by typing."""


def open_item(conn: sqlite3.Connection, user_id: int, assessment_id: int, item_id: int) -> sqlite3.Row:
    """The item, if it can still be answered. Raises LookupError or Closed."""
    row = conn.execute("SELECT status FROM assessments WHERE id = ? AND user_id = ?", (assessment_id, user_id)).fetchone()
    if row is None:
        raise LookupError("Quiz not found.")
    if row["status"] != "GENERATED":
        raise Closed("This quiz was already submitted.")
    item = conn.execute(
        "SELECT * FROM assessment_items WHERE id = ? AND assessment_id = ?", (item_id, assessment_id)
    ).fetchone()
    if item is None:
        raise LookupError("That question is not part of this quiz.")
    if item["response_text"] is not None:
        raise Closed("That question was already answered.")
    return item


def _record(conn: sqlite3.Connection, assessment_id: int, item_id: int, text: str, feedback: dict | None,
            now: datetime, fingerprint, also=None) -> bool:
    """Save the answer, then (same transaction) run `also(conn)`. Returns True when that was the last
    unanswered item, after moving the quiz to SUBMITTED."""
    with conn:
        updated = conn.execute(
            "UPDATE assessment_items SET response_text = ?, answered_at = ?, feedback_json = ?"
            " WHERE id = ? AND response_text IS NULL",
            (text, db.utc_timestamp(now), json.dumps(feedback, ensure_ascii=False) if feedback else None, item_id),
        ).rowcount
        if updated != 1:
            raise Closed("That question was already answered.")
        if also:
            also(conn)
        items = conn.execute(
            "SELECT prompt, response_text FROM assessment_items WHERE assessment_id = ? ORDER BY id", (assessment_id,)
        ).fetchall()
        if any(i["response_text"] is None for i in items):
            return False
        conn.execute(
            "UPDATE assessments SET status = 'SUBMITTED', submitted_at = ?, fingerprint = ?"
            " WHERE id = ? AND status = 'GENERATED'",
            (db.utc_timestamp(now), fingerprint([(i["prompt"], i["response_text"]) for i in items]), assessment_id),
        )
    return True


def answer_item(conn: sqlite3.Connection, user_id: int, assessment_id: int, item_id: int, text: str,
                now: datetime, fingerprint) -> bool:
    """Save one answer (checking it at once unless the model grades it). Returns True when that was
    the last unanswered item, after moving the quiz to SUBMITTED."""
    item = open_item(conn, user_id, assessment_id, item_id)
    if item["item_type"] in SPEAKING_TYPES:
        raise NeedsRecording("Record your answer to this question, or skip it.")
    feedback = None if item["item_type"] == "WRITE" else evaluate(item, text)
    return _record(conn, assessment_id, item_id, text, feedback, now, fingerprint)


def answer_audio(conn: sqlite3.Connection, user_id: int, assessment_id: int, item_id: int, analysis: dict,
                 now: datetime, fingerprint) -> bool:
    """Score a recorded answer from the speech service's analysis and save it with its measurements.
    The caller has checked retry_reason() first: a recording that can't be scored isn't an answer."""
    item = open_item(conn, user_id, assessment_id, item_id)
    if item["item_type"] not in SPEAKING_TYPES:
        raise LookupError("That question is not answered by recording.")
    key = json.loads(item["answer_json"])
    token = json.loads(item["expected_criteria_json"])["concepts"][0]["token"]
    scored = speaking.score_read_aloud(key["display"], token, key.get("targets") or [], analysis)
    if key.get("explain") and scored["evidence"][0]["outcome"] != "HIT":
        scored["feedback"] = f"{scored['feedback']} {key['explain']}"
    row = speaking.attempt_row(analysis, scored)

    def save_attempt(c: sqlite3.Connection) -> None:
        c.execute(
            "INSERT INTO speech_attempts (assessment_item_id, user_id, transcript, pron_score, accuracy, duration_ms,"
            " speech_ms, onset_ms, pause_count, longest_pause_ms, words_per_min, words_json, phones_json, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (item_id, user_id, row["transcript"], row["pron_score"], row["accuracy"], row["duration_ms"],
             row["speech_ms"], row["onset_ms"], row["pause_count"], row["longest_pause_ms"], row["words_per_min"],
             json.dumps(row["words"], ensure_ascii=False), json.dumps(row["phones"], ensure_ascii=False),
             db.utc_timestamp(now)),
        )

    return _record(conn, assessment_id, item_id, row["transcript"], scored, now, fingerprint, also=save_attempt)


def skip_speaking(conn: sqlite3.Connection, user_id: int, assessment_id: int, item_id: int, now: datetime,
                  fingerprint) -> bool:
    """Skip a speaking question (no microphone right now). It records no evidence: it neither counts
    against the learner's speaking nor as correct."""
    item = open_item(conn, user_id, assessment_id, item_id)
    if item["item_type"] not in SPEAKING_TYPES:
        raise LookupError("Only speaking questions can be skipped.")
    key = json.loads(item["answer_json"])
    feedback = {"feedback": "Skipped.", "evidence": [], "answer": key["display"], "skipped": True}
    return _record(conn, assessment_id, item_id, "", feedback, now, fingerprint)
