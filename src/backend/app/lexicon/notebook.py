"""The notebook by day: what the learner wrote, with the words they have kept picked out of their sentences.

A word is "lit" when they got it right the last time it was asked.
"""

import json
import re
import sqlite3
import unicodedata

from . import bank
from .analyze import analyze, normalize, plain, tokens
from .parse import could_be_english, parse_term
from .verbs import VerbData
from ..schemas import normalize_token

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def _lit(row: sqlite3.Row) -> bool:
    return bank.strength(row) in ("learning", "strong")


def _read(term: sqlite3.Row, verbs: VerbData) -> tuple[str, str | None]:
    """The Spanish of a logged term, and the meaning logged with it."""
    if term["meaning"]:
        return term["original_text"], term["meaning"]
    parsed = parse_term(term["original_text"], verbs)
    return (parsed.spanish, parsed.meaning) if parsed.spanish else (term["original_text"], None)


def _is_form(row: sqlite3.Row, text: str) -> bool:
    """"quisiera - I would like" is what the form means. The word itself, querer, means something else."""
    return row["kind"] == "WORD" and len(text.split()) == 1 and normalize(text) != row["headword"]


def set_meaning(conn: sqlite3.Connection, verbs: VerbData, user_id: int, session_id: int,
                term_id: int, entry_id: int | None, meaning: str) -> None:
    """Correct what a word in a session means, there and on the word's page. "" goes back to the dictionary's.
    Raises LookupError when that word isn't in that session."""
    term = conn.execute("SELECT * FROM study_terms WHERE id = ? AND study_session_id = ?", (term_id, session_id)).fetchone()
    if term is None:
        raise LookupError
    linked = [r["bank_entry_id"] for r in conn.execute(
        "SELECT b.bank_entry_id FROM bank_entry_concepts b JOIN bank_entries e ON e.id = b.bank_entry_id"
        " WHERE b.concept_id = ? AND b.role = 'TERM' AND e.user_id = ?", (term["concept_id"], user_id))]
    if entry_id is not None and entry_id not in linked:
        raise LookupError
    text, _ = _read(term, verbs)
    if len(linked) <= 1:  # with several, the meaning belongs to one word, not to what was logged
        conn.execute("UPDATE study_terms SET original_text = ?, meaning = ? WHERE id = ?", (text, meaning or None, term_id))
    if entry_id is None:
        return
    row = bank.get_entry_row(conn, user_id, entry_id)
    if len(linked) == 1 and _is_form(row, text):
        key = (entry_id, normalize(text))
        form = conn.execute("SELECT analysis_json FROM bank_forms WHERE bank_entry_id = ? AND form = ?", key).fetchone()
        if form:
            analysis = json.loads(form["analysis_json"])
            analysis.pop("meaning", None)
            if meaning:
                analysis["meaning"] = meaning
            conn.execute("UPDATE bank_forms SET analysis_json = ? WHERE bank_entry_id = ? AND form = ?",
                         (json.dumps(analysis, ensure_ascii=False), *key))
        return
    bank.set_user_translation(conn, entry_id, meaning or None)


def set_term(conn: sqlite3.Connection, verbs: VerbData, user_id: int, session_id: int, term_id: int, text: str,
             meaning: str | None = None) -> None:
    """Correct the Spanish of a logged term. The learner's own meaning stays unless a new one is given ("" removes
    it). Raises LookupError when the term isn't in that session, ValueError when the correction can't be filed."""
    term = conn.execute(
        "SELECT t.*, s.created_at FROM study_terms t JOIN study_sessions s ON s.id = t.study_session_id"
        " WHERE t.id = ? AND t.study_session_id = ?", (term_id, session_id)).fetchone()
    if term is None:
        raise LookupError
    old_text, logged = _read(term, verbs)
    rows = conn.execute(
        f"{bank.ENTRY_SELECT} JOIN bank_entry_concepts own ON own.bank_entry_id = e.id AND own.role = 'TERM'"
        " WHERE own.concept_id = ? AND e.user_id = ?", (term["concept_id"], user_id)).fetchall()
    if len(rows) > 1:
        raise ValueError("This was saved as separate words, so its text can't be changed.")
    own = logged
    if rows and _is_form(rows[0], old_text):
        form = conn.execute("SELECT analysis_json FROM bank_forms WHERE bank_entry_id = ? AND form = ?",
                            (rows[0]["id"], normalize(old_text))).fetchone()
        own = (json.loads(form["analysis_json"]).get("meaning") if form else None) or logged
    elif rows:
        own = rows[0]["user_translation"] or logged
    typed = parse_term(text, verbs)
    # "maleta - suitcase" brings its meaning. "ojo: cuidado" is all Spanish, and stays whole.
    if (typed.spanish and typed.meaning and could_be_english(typed.meaning, verbs)
            and parse_term(old_text, verbs).meaning is None
            and not set(tokens(typed.meaning)) <= set(tokens(old_text))):
        text = typed.spanish
        meaning = meaning or typed.meaning
    if meaning is not None:
        own = meaning or None
    if own is None and typed.is_english:
        raise ValueError(f"“{text}” reads as English. Add what it means if it is Spanish.")

    token = normalize_token(text)
    concept = bank.term_concept(conn, token)
    if conn.execute("SELECT 1 FROM study_terms WHERE study_session_id = ? AND concept_id = ? AND id != ?",
                    (session_id, concept, term_id)).fetchone():
        raise ValueError(f"“{text}” is already in this entry.")
    conn.execute("UPDATE study_terms SET concept_id = ?, original_text = ?, meaning = ? WHERE id = ?",
                 (concept, text, own, term_id))
    if concept != term["concept_id"]:
        words_only = bool(rows) and bank.saved_as_words(rows[0], old_text)
        entry_ids = bank.correct_term(conn, verbs, user_id, term["concept_id"], concept, text, term["created_at"], own,
                                      keep_phrase=not words_only)
        if not entry_ids:
            raise ValueError(f"There is no Spanish word to save in “{text}”.")
        # "" only means this session no longer says. Another may have.
        if meaning or meaning == "" and bank.only_from(conn, user_id, entry_ids[0], term_id):
            set_meaning(conn, verbs, user_id, session_id, term_id, entry_ids[0], meaning)
    elif meaning is not None:
        set_meaning(conn, verbs, user_id, session_id, term_id, rows[0]["id"] if rows else None, meaning)


class _Entries:
    def __init__(self, conn: sqlite3.Connection, verbs: VerbData, user_id: int):
        self.verbs = verbs
        self.rows = {r["id"]: r for r in conn.execute(f"{bank.ENTRY_SELECT} WHERE e.user_id = ?", (user_id,))}
        self.by_lemma: dict[str, int] = {}
        self.by_form: dict[str, list[int]] = {}
        self.phrases: dict[tuple[str, ...], int] = {}
        self.form_meanings: dict[tuple[int, str], str] = {}
        for r in self.rows.values():
            if r["kind"] == "PHRASE":
                self.phrases[tuple(t.casefold() for t in _WORD.findall(r["phrase_text"]))] = r["id"]
            else:
                self.by_lemma[r["lemma"]] = r["id"]
        for f in conn.execute("SELECT f.bank_entry_id, f.form, f.analysis_json FROM bank_forms f JOIN bank_entries e"
                              " ON e.id = f.bank_entry_id WHERE e.user_id = ? AND e.kind = 'WORD'"
                              " ORDER BY e.id", (user_id,)):
            self.by_form.setdefault(f["form"], []).append(f["bank_entry_id"])
            if meaning := json.loads(f["analysis_json"]).get("meaning"):
                self.form_meanings[f["bank_entry_id"], f["form"]] = meaning
        self.longest = max(map(len, self.phrases), default=0)

    def parts(self, sentence: str) -> list[dict]:
        """The sentence cut into pieces, so that joining them gives it back unchanged."""
        text = unicodedata.normalize("NFC", sentence)
        spans = [m.span() for m in _WORD.finditer(text)]
        surfaces = [text[a:b].casefold() for a, b in spans]
        words = analyze(text, self.verbs).words
        out: list[dict] = []
        at = i = 0
        while i < len(spans):
            n, entry_id = 1, None
            for size in range(min(self.longest, len(spans) - i), 1, -1):
                if entry_id := self.phrases.get(tuple(surfaces[i:i + size])):
                    n = size
                    break
            if entry_id is None:
                # A form never met only counts by how it reads here: "mi casa" isn't casar.
                met = self.by_form.get(surfaces[i], [])
                read_here = self.by_lemma.get(words[i].lemma) if words[i].is_content else None
                entry_id = read_here if read_here in met or not met else met[-1]
            if entry_id is not None:
                start, end = spans[i][0], spans[i + n - 1][1]
                if start > at:
                    out.append({"text": text[at:start]})
                out.append({"text": text[start:end], "entry_id": entry_id, "lit": _lit(self.rows[entry_id])})
                at = end
            i += n
        if at < len(text):
            out.append({"text": text[at:]})
        return out

    def term(self, term: sqlite3.Row, entry_ids: list[int]) -> list[dict]:
        text, meaning = _read(term, self.verbs)
        rows = [self.rows[i] for i in entry_ids]
        if len(rows) > 1:  # a phrase saved as its words only
            return [{"term_id": term["id"], "entry_id": r["id"], "text": r["headword"],
                     "meaning": bank.translation(r), "lit": _lit(r)} for r in rows]
        row = rows[0] if rows else None
        if row:
            # What the word's own page says comes first, so a correction made there shows here too.
            own = (self.form_meanings.get((row["id"], normalize(text))) if _is_form(row, text)
                   else row["user_translation"])
            meaning = own or meaning or bank.translation(row)
        return [{"term_id": term["id"], "entry_id": row["id"] if row else None, "text": text,
                 "meaning": meaning, "lit": bool(row) and _lit(row)}]


def by_day(conn: sqlite3.Connection, verbs: VerbData, user_id: int, q: str, limit: int, offset: int) -> dict:
    """Study sessions, newest first. A search looks through sentences, words, meanings and where they were met."""
    sessions = conn.execute(
        "SELECT id, created_at, activity_type, duration_minutes, context_text FROM study_sessions"
        " WHERE user_id = ? ORDER BY id DESC", (user_id,)).fetchall()
    sentences: dict[int, list[str]] = {}
    for r in conn.execute("SELECT s.study_session_id, s.sentence_text FROM study_sentences s JOIN study_sessions ss"
                          " ON ss.id = s.study_session_id WHERE ss.user_id = ? ORDER BY s.id", (user_id,)):
        sentences.setdefault(r["study_session_id"], []).append(r["sentence_text"])
    terms: dict[int, list[sqlite3.Row]] = {}
    for r in conn.execute("SELECT t.* FROM study_terms t JOIN study_sessions ss ON ss.id = t.study_session_id"
                          " WHERE ss.user_id = ? ORDER BY t.id", (user_id,)):
        terms.setdefault(r["study_session_id"], []).append(r)

    if needle := plain(q):
        def text(s: sqlite3.Row) -> str:
            said = [t[k] or "" for t in terms.get(s["id"], []) for k in ("original_text", "meaning")]
            return plain("\n".join([s["context_text"], *sentences.get(s["id"], []), *said]))
        sessions = [s for s in sessions if needle in text(s)]

    page = sessions[offset:offset + limit]
    entries = _Entries(conn, verbs, user_id)
    linked: dict[int, list[int]] = {}
    for r in conn.execute(
        "SELECT b.concept_id, b.bank_entry_id FROM bank_entry_concepts b JOIN bank_entries e ON e.id = b.bank_entry_id"
        " WHERE e.user_id = ? AND b.role = 'TERM' ORDER BY e.id", (user_id,)
    ):
        linked.setdefault(r["concept_id"], []).append(r["bank_entry_id"])
    return {
        "total": len(sessions),
        "items": [{
            **dict(s),
            "sentences": [entries.parts(x) for x in sentences.get(s["id"], [])],
            "words": [w for t in terms.get(s["id"], [])
                      for w in entries.term(t, linked.get(t["concept_id"], []))],
        } for s in page],
    }
