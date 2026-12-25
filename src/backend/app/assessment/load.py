"""Reading a stored quiz back in the shape the API returns. Shared by every route that answers with a quiz."""

import json
import sqlite3

from fastapi import HTTPException

from .. import progression
from ..lexicon.verbs import VerbData
from ..practice.context import load_entries
from ..practice.tips import tip
from ..schemas import AssessmentItemOut, AssessmentOut, AwardOut
from . import grade as grading
from .feedback import ItemFeedback
from .progress import quiz_progress


def _correct_count(items: list[AssessmentItemOut]) -> int:
    return sum(1 for i in items if i.outcome == "HIT")


def load_assessment(conn: sqlite3.Connection, user_id: int, assessment_id: int, *, recap: VerbData | None = None) -> AssessmentOut:
    """Pass the verb data as recap to add, once graded, what the quiz changed (XP, skills, rank) and a tip for
    each missed answer. Left out of lists, where it would be slow."""
    row = conn.execute(
        "SELECT id, kind, focus, status, created_at, submitted_at, graded_at, grading_error FROM assessments"
        " WHERE id = ? AND user_id = ?",
        (assessment_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Quiz not found.")
    items, hints_missing = [], False
    rows = conn.execute("SELECT * FROM assessment_items WHERE assessment_id = ? ORDER BY id", (assessment_id,)).fetchall()
    for r in rows:
        feedback = ItemFeedback.model_validate_json(r["feedback_json"]) if r["feedback_json"] else None
        if r["checker_findings_json"] and json.loads(r["checker_findings_json"]).get("status") != "ok":
            hints_missing = True
        items.append(
            AssessmentItemOut(
                id=r["id"],
                prompt=r["prompt"],
                concepts=[c["token"] for c in json.loads(r["expected_criteria_json"])["concepts"]],
                response_text=r["response_text"],
                feedback=feedback.feedback if feedback else None,
                evidence=feedback.evidence if feedback else [],
                item_type=r["item_type"], modality=r["modality"], skill=r["skill"], stage=r["stage"],
                payload=json.loads(r["payload_json"] or "{}"),
                entry_id=r["bank_entry_id"],
                answer=feedback.answer if feedback else None,
                outcome=feedback.outcome if feedback else None,
                speech=feedback.speech if feedback else None,
                skipped=feedback.skipped if feedback else False,
            )
        )
    graded = row["status"] == "GRADED"
    if graded and recap and any(i.outcome in ("MISS", "PARTIAL") for i in items):
        entries = load_entries(conn, recap, user_id)
        by_id = {e.id: e for e in entries}
        for r, item in zip(rows, items):
            entry = by_id.get(item.entry_id)  # None once the word was deleted from the bank
            if entry and item.outcome:
                item.tip = tip(r, item.answer or "", item.outcome, entry, entries, recap)
    source = grading.xp_source(row["kind"])
    award = progression.existing_award(conn, user_id, source, assessment_id) if graded else None
    return AssessmentOut(
        id=row["id"],
        kind=row["kind"],
        focus=row["focus"],
        status=row["status"],
        created_at=row["created_at"],
        submitted_at=row["submitted_at"],
        graded_at=row["graded_at"],
        grading_error=row["grading_error"] if row["status"] == "SUBMITTED" else None,
        grading=row["status"] == "SUBMITTED" and row["grading_error"] is None,
        grammar_hints_unavailable=hints_missing,
        correct=_correct_count(items) if graded else None,
        items=items,
        award=AwardOut(**vars(award)) if award else None,
        progress=quiz_progress(conn, user_id, assessment_id, source, row["graded_at"]) if graded and recap else None,
    )
