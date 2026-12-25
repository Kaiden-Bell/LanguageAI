import logging
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import db, progression
from ..deps import CurrentUser, get_db, ready_user
from ..lexicon import bank, notebook
from ..schemas import AwardOut, StudySessionCreated, StudySessionIn, StudySessionOut, StudySessionPage, StudySessionPatch, normalize_token

router = APIRouter(prefix="/api/study-sessions", tags=["study-sessions"])

TERM_CATEGORY = "VOCABULARY"
log = logging.getLogger(__name__)


def _add_to_word_bank(conn: sqlite3.Connection, verbs, user_id: int, terms: list[tuple[int, str, str | None]], now: str,
                      words_only: set[str] = frozenset()) -> None:
    """Inside the session's transaction, but in a savepoint: a word-bank bug must never lose the
    session. Anything skipped here is picked up by the startup backfill."""
    conn.execute("SAVEPOINT word_bank")
    try:
        for concept_id, text, meaning in terms:
            bank.ingest_term(conn, verbs, user_id, concept_id, text, now,
                             keep_phrase=normalize_token(text) not in words_only, meaning=meaning)
    except Exception:
        conn.execute("ROLLBACK TO word_bank")
        log.exception("could not add terms to the word bank")
    conn.execute("RELEASE word_bank")


def _hydrate(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[StudySessionOut]:
    ids = [r["id"] for r in rows]
    marks = ",".join("?" * len(ids))
    terms: dict[int, list[str]] = {i: [] for i in ids}
    sentences: dict[int, list[str]] = {i: [] for i in ids}
    if ids:
        for r in conn.execute(
            f"SELECT study_session_id, original_text, meaning FROM study_terms WHERE study_session_id IN ({marks}) ORDER BY id", ids
        ):
            terms[r["study_session_id"]].append(
                f"{r['original_text']} - {r['meaning']}" if r["meaning"] else r["original_text"])
        for r in conn.execute(
            f"SELECT study_session_id, sentence_text FROM study_sentences WHERE study_session_id IN ({marks}) ORDER BY id", ids
        ):
            sentences[r["study_session_id"]].append(r["sentence_text"])
    return [
        StudySessionOut(**{k: r[k] for k in r.keys()}, terms=terms[r["id"]], sentences=sentences[r["id"]])
        for r in rows
    ]


_COLUMNS = (
    "id, language_code, mode, activity_type, duration_minutes, context_text, created_at, completed_at"
)


@router.post("", status_code=201, response_model=StudySessionCreated)
def create_study_session(
    body: StudySessionIn, request: Request, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)
):
    now = datetime.now(timezone.utc)
    # One transaction: the session, its terms/concepts, its sentences and its XP award are saved
    # together or not at all.
    with conn:
        session_id = conn.execute(
            "INSERT INTO study_sessions (user_id, language_code, mode, activity_type, duration_minutes,"
            " context_text, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user.id, body.language_code, body.mode, body.activity_type,
                body.duration_minutes, body.context_text, db.utc_timestamp(now),
            ),
        ).lastrowid
        typed: list[tuple[int, str, str | None]] = []
        for term in body.terms:
            conn.execute(
                "INSERT OR IGNORE INTO concepts (language_code, token, category) VALUES (?, ?, ?)",
                (body.language_code, normalize_token(term), TERM_CATEGORY),
            )
            concept_id = conn.execute(
                "SELECT id FROM concepts WHERE language_code = ? AND category = ? AND token = ?",
                (body.language_code, TERM_CATEGORY, normalize_token(term)),
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO study_terms (study_session_id, concept_id, original_text, meaning) VALUES (?, ?, ?, ?)",
                (session_id, concept_id, term, body.meanings.get(term)),
            )
            typed.append((concept_id, term, body.meanings.get(term)))
        _add_to_word_bank(conn, request.app.state.verbs, user.id, typed, db.utc_timestamp(now),
                          {normalize_token(w) for w in body.words_only})
        for sentence in body.sentences:
            conn.execute(
                "INSERT INTO study_sentences (study_session_id, sentence_text) VALUES (?, ?)",
                (session_id, sentence),
            )
        award = progression.award_xp(
            conn, user.id, "STUDY_SESSION", session_id,
            progression.session_base_xp(body.duration_minutes), now, request.app.state.settings.tz,
        )
    request.app.state.enricher.kick()
    row = conn.execute(f"SELECT {_COLUMNS} FROM study_sessions WHERE id = ?", (session_id,)).fetchone()
    created = _hydrate(conn, [row])[0]
    return StudySessionCreated(**created.model_dump(), award=AwardOut(**vars(award)))


@router.get("", response_model=StudySessionPage)
def list_study_sessions(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(ready_user),
    conn=Depends(get_db),
):
    """Newest first."""
    total = conn.execute("SELECT COUNT(*) FROM study_sessions WHERE user_id = ?", (user.id,)).fetchone()[0]
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM study_sessions WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
        (user.id, limit, offset),
    ).fetchall()
    return StudySessionPage(total=total, items=_hydrate(conn, rows))


@router.get("/{session_id}", response_model=StudySessionOut)
def get_study_session(session_id: int, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM study_sessions WHERE id = ? AND user_id = ?", (session_id, user.id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Study session not found.")
    return _hydrate(conn, [row])[0]


@router.patch("/{session_id}", response_model=StudySessionOut)
def edit_study_session(session_id: int, body: StudySessionPatch, request: Request,
                       user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    if conn.execute("SELECT 1 FROM study_sessions WHERE id = ? AND user_id = ?", (session_id, user.id)).fetchone() is None:
        raise HTTPException(404, "Study session not found.")
    with conn:
        if body.context_text is not None:
            conn.execute("UPDATE study_sessions SET context_text = ? WHERE id = ?", (body.context_text, session_id))
        if body.sentences is not None:
            # In place: a sentence's id is its age, and a corrected old one must not pass for the newest.
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM study_sentences WHERE study_session_id = ? ORDER BY id", (session_id,))]
            if len(body.sentences) > len(ids):
                raise HTTPException(422, "Log a new session to add a sentence.")
            for sentence_id, text in zip(ids, body.sentences):
                conn.execute("UPDATE study_sentences SET sentence_text = ? WHERE id = ?", (text, sentence_id))
            for sentence_id in ids[len(body.sentences):]:
                conn.execute("DELETE FROM study_sentences WHERE id = ?", (sentence_id,))
        try:
            for m in body.meanings:
                notebook.set_meaning(conn, request.app.state.verbs, user.id, session_id, m.term_id, m.entry_id, m.meaning)
        except LookupError:
            raise HTTPException(404, "That word is not in this session.")
        # An unstarted warm-up may quote what was just corrected. Today builds a new one.
        conn.execute(
            "DELETE FROM assessments WHERE user_id = ? AND kind = 'WARMUP' AND status = 'GENERATED' AND NOT EXISTS"
            " (SELECT 1 FROM assessment_items i WHERE i.assessment_id = assessments.id AND i.response_text IS NOT NULL)",
            (user.id,))
    row = conn.execute(f"SELECT {_COLUMNS} FROM study_sessions WHERE id = ?", (session_id,)).fetchone()
    return _hydrate(conn, [row])[0]


@router.delete("/{session_id}")
def delete_study_session(session_id: int, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    """Delete a session logged by mistake: its terms, sentences, the words only it added, and the XP it
    earned, so total XP and that day's streak read as if it was never logged. Quiz results stay: they
    were earned answering real questions. Ranks won in boss battles are kept."""
    row = conn.execute("SELECT id FROM study_sessions WHERE id = ? AND user_id = ?", (session_id, user.id)).fetchone()
    if row is None:
        raise HTTPException(404, "Study session not found.")
    with conn:
        concepts = [r[0] for r in conn.execute(
            "SELECT DISTINCT concept_id FROM study_terms WHERE study_session_id = ?", (session_id,))]
        xp = conn.execute(
            "SELECT COALESCE(SUM(awarded_xp), 0) FROM xp_events WHERE user_id = ? AND source_type = 'STUDY_SESSION'"
            " AND source_id = ?", (user.id, session_id)).fetchone()[0]
        conn.execute("DELETE FROM xp_events WHERE user_id = ? AND source_type = 'STUDY_SESSION' AND source_id = ?",
                     (user.id, session_id))
        conn.execute("DELETE FROM concept_evidence WHERE study_session_id = ?", (session_id,))
        conn.execute("DELETE FROM study_sessions WHERE id = ?", (session_id,))  # terms and sentences cascade
        words = bank.forget_terms(conn, user.id, concepts)
    return {"deleted": session_id, "xp_removed": xp, "entries_removed": words}
