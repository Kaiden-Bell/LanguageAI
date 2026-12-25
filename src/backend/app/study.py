"""Saving and listing study sessions, for the app and the public API alike."""

import logging
import sqlite3
from datetime import datetime

from . import db, progression
from .lexicon import bank
from .schemas import (
    AwardOut,
    StudySessionCreated,
    StudySessionIn,
    StudySessionOut,
    StudySessionPage,
    normalize_token,
)

TERM_CATEGORY = "VOCABULARY"
log = logging.getLogger(__name__)

COLUMNS = (
    "id, language_code, mode, activity_type, duration_minutes, context_text, created_at, completed_at"
)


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


def hydrate(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[StudySessionOut]:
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


def create(conn: sqlite3.Connection, verbs, user_id: int, body: StudySessionIn, now: datetime, tz) -> StudySessionCreated:
    """The caller kicks the enricher afterwards, to look the new words up."""
    # One transaction: the session, its terms/concepts, its sentences and its XP award are saved
    # together or not at all.
    with conn:
        session_id = conn.execute(
            "INSERT INTO study_sessions (user_id, language_code, mode, activity_type, duration_minutes,"
            " context_text, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id, body.language_code, body.mode, body.activity_type,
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
        _add_to_word_bank(conn, verbs, user_id, typed, db.utc_timestamp(now),
                          {normalize_token(w) for w in body.words_only})
        for sentence in body.sentences:
            conn.execute(
                "INSERT INTO study_sentences (study_session_id, sentence_text) VALUES (?, ?)",
                (session_id, sentence),
            )
        award = progression.award_xp(
            conn, user_id, "STUDY_SESSION", session_id,
            progression.session_base_xp(body.duration_minutes), now, tz,
        )
    row = conn.execute(f"SELECT {COLUMNS} FROM study_sessions WHERE id = ?", (session_id,)).fetchone()
    created = hydrate(conn, [row])[0]
    return StudySessionCreated(**created.model_dump(), award=AwardOut(**vars(award)))


def newest(conn: sqlite3.Connection, user_id: int, limit: int, offset: int) -> StudySessionPage:
    total = conn.execute("SELECT COUNT(*) FROM study_sessions WHERE user_id = ?", (user_id,)).fetchone()[0]
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM study_sessions WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
        (user_id, limit, offset),
    ).fetchall()
    return StudySessionPage(total=total, items=hydrate(conn, rows))
