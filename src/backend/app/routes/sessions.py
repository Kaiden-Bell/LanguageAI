from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import study
from ..deps import CurrentUser, get_db, ready_user
from ..lexicon import bank, notebook
from ..schemas import StudySessionCreated, StudySessionIn, StudySessionOut, StudySessionPage, StudySessionPatch

router = APIRouter(prefix="/api/study-sessions", tags=["study-sessions"])


@router.post("", status_code=201, response_model=StudySessionCreated)
def create_study_session(
    body: StudySessionIn, request: Request, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)
):
    created = study.create(conn, request.app.state.verbs, user.id, body, datetime.now(timezone.utc),
                           request.app.state.settings.tz)
    request.app.state.enricher.kick()
    return created


@router.get("", response_model=StudySessionPage)
def list_study_sessions(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(ready_user),
    conn=Depends(get_db),
):
    """Newest first."""
    return study.newest(conn, user.id, limit, offset)


@router.get("/{session_id}", response_model=StudySessionOut)
def get_study_session(session_id: int, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    row = conn.execute(
        f"SELECT {study.COLUMNS} FROM study_sessions WHERE id = ? AND user_id = ?", (session_id, user.id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Study session not found.")
    return study.hydrate(conn, [row])[0]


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
            meanings = {m.term_id: m.meaning for m in body.meanings}
            for t in body.terms:
                notebook.set_term(conn, request.app.state.verbs, user.id, session_id, t.term_id, t.text,
                                  meanings.get(t.term_id))
            for m in body.meanings:
                if any(t.term_id == m.term_id for t in body.terms):
                    continue  # went to the corrected word above, not to the mistake
                notebook.set_meaning(conn, request.app.state.verbs, user.id, session_id, m.term_id, m.entry_id, m.meaning)
        except LookupError:
            raise HTTPException(404, "That word is not in this session.")
        except ValueError as e:
            raise HTTPException(422, str(e))
        # An unstarted warm-up may quote what was just corrected. Today builds a new one.
        conn.execute(
            "DELETE FROM assessments WHERE user_id = ? AND kind = 'WARMUP' AND status = 'GENERATED' AND NOT EXISTS"
            " (SELECT 1 FROM assessment_items i WHERE i.assessment_id = assessments.id AND i.response_text IS NOT NULL)",
            (user.id,))
    if body.terms:
        request.app.state.enricher.kick()
    row = conn.execute(f"SELECT {study.COLUMNS} FROM study_sessions WHERE id = ?", (session_id,)).fetchone()
    return study.hydrate(conn, [row])[0]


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
