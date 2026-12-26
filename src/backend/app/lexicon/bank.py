"""The learner's word bank: turning logged terms into entries, and reading entries back.

Writes here run inside the caller's transaction (session save, startup backfill), and make no
network calls. Dictionary data arrives later through enrich.py.
"""

import json
import sqlite3
from datetime import datetime, timezone
from difflib import SequenceMatcher

from .. import db
from .analyze import TermAnalysis, WordAnalysis, analyze, cut, normalize, plain, tokens
from .parse import ParsedTerm, parse_term
from .regular import is_irregular
from .grammar_terms import CORE_TENSES, FUNCTION_GLOSS, PERSONS, TENSES, describe_form, FUNCTION_WORDS
from .sources import ATTRIBUTION
from .verbs import VerbData

LANGUAGE = "es"
LEMMA_CATEGORY = "LEMMA"  # concepts owned by word entries
TERM_CATEGORY = "VOCABULARY"  # concepts created from typed study terms (Level 1)
MANUAL_CATEGORY = "MANUAL"  # words and phrases the learner added straight to the bank, outside a session
_ARTICLES = frozenset("el la los las un una unos unas".split())


# ---------------------------------------------------------------- writes


def _concept(conn: sqlite3.Connection, category: str, token: str) -> int:
    conn.execute("INSERT OR IGNORE INTO concepts (language_code, token, category) VALUES (?, ?, ?)",
                 (LANGUAGE, token, category))
    return conn.execute("SELECT id FROM concepts WHERE language_code = ? AND category = ? AND token = ?",
                        (LANGUAGE, category, token)).fetchone()["id"]


def term_concept(conn: sqlite3.Connection, token: str) -> int:
    """The concept a term logged in a study session is filed under."""
    return _concept(conn, "VOCABULARY", token)


def ensure_lexeme(conn: sqlite3.Connection, lemma: str, pos: str | None) -> int:
    conn.execute("INSERT OR IGNORE INTO lexemes (language_code, lemma, pos) VALUES (?, ?, ?)", (LANGUAGE, lemma, pos))
    row = conn.execute("SELECT id, pos, redirect_lexeme_id FROM lexemes WHERE language_code = ? AND lemma = ?",
                       (LANGUAGE, lemma)).fetchone()
    if row["redirect_lexeme_id"]:
        return row["redirect_lexeme_id"]
    if pos == "VERB" and row["pos"] != "VERB":
        conn.execute("UPDATE lexemes SET pos = 'VERB' WHERE id = ?", (row["id"],))
    return row["id"]


def ensure_word_entry(conn: sqlite3.Connection, user_id: int, lexeme_id: int, now: str) -> int:
    lemma = conn.execute("SELECT lemma FROM lexemes WHERE id = ?", (lexeme_id,)).fetchone()["lemma"]
    concept_id = _concept(conn, LEMMA_CATEGORY, lemma)
    conn.execute(
        "INSERT OR IGNORE INTO bank_entries (user_id, concept_id, kind, lexeme_id, due_at, created_at)"
        " VALUES (?, ?, 'WORD', ?, ?, ?)",
        (user_id, concept_id, lexeme_id, now, now),
    )
    return conn.execute("SELECT id FROM bank_entries WHERE user_id = ? AND concept_id = ?",
                        (user_id, concept_id)).fetchone()["id"]


def _phrase_entry(conn: sqlite3.Connection, user_id: int, concept_id: int, text: str, now: str) -> int:
    conn.execute(
        "INSERT OR IGNORE INTO bank_entries (user_id, concept_id, kind, phrase_text, due_at, created_at)"
        " VALUES (?, ?, 'PHRASE', ?, ?, ?)",
        (user_id, concept_id, text, now, now),
    )
    return conn.execute("SELECT id FROM bank_entries WHERE user_id = ? AND concept_id = ?",
                        (user_id, concept_id)).fetchone()["id"]


def _link(conn, entry_id: int, concept_id: int, role: str) -> None:
    conn.execute("INSERT OR IGNORE INTO bank_entry_concepts (bank_entry_id, concept_id, role) VALUES (?, ?, ?)",
                 (entry_id, concept_id, role))


def _form(conn, entry_id: int, form: str, analysis: dict, now: str) -> None:
    conn.execute("INSERT OR IGNORE INTO bank_forms (bank_entry_id, form, analysis_json, first_seen_at) VALUES (?, ?, ?, ?)",
                 (entry_id, form, json.dumps(analysis, ensure_ascii=False), now))


def _word(conn, user_id: int, word: WordAnalysis, now: str) -> int:
    entry_id = ensure_word_entry(conn, user_id, ensure_lexeme(conn, word.lemma, word.pos), now)
    _form(conn, entry_id, word.surface, word.to_json(), now)
    return entry_id


PHRASE_CATEGORY = "PHRASE"  # concepts owned by phrase entries (the Spanish phrase, normalised)


def _set_meaning(conn, entry_id: int, meaning: str | None) -> None:
    if meaning:
        conn.execute("UPDATE bank_entries SET user_translation = COALESCE(user_translation, ?) WHERE id = ?",
                     (meaning[:200], entry_id))


def names_a_noun(analysis: TermAnalysis) -> bool:
    """"la maleta" is the word maleta, not a phrase to learn. "la extraño" (I miss her) is one."""
    content = analysis.content_words
    return (analysis.kind == "PHRASE" and len(content) == 1 and content[0].pos != "VERB"
            and all(w.is_content or w.surface in _ARTICLES for w in analysis.words))


def ingest_term(conn: sqlite3.Connection, verbs: VerbData, user_id: int, concept_id: int, text: str,
                now: str | None = None, *, keep_phrase: bool = True, meaning: str | None = None) -> list[int]:
    """Add one logged term to the bank. Returns entry ids.

    The typed text is parsed first (parse.py): a label like "phrase:" is dropped, an English meaning
    after a dash becomes the learner's translation, and English words never become entries. A phrase
    gets its own entry plus one per content word; with keep_phrase=False only the words are kept.

    With a meaning, the learner has already said which side is the Spanish, so nothing is guessed.
    """
    now = now or db.utc_timestamp()
    parsed = ParsedTerm(text, meaning, None) if meaning else parse_term(text, verbs)
    if parsed.is_english:
        return []
    analysis: TermAnalysis = analyze(parsed.spanish, verbs, parsed.meaning)
    if meaning and analysis.head and analysis.head.pos == "ENGLISH":
        analysis.head.pos = None  # "once" is eleven here: they said so
    if not analysis.content_words:
        if analysis.kind == "WORD" and analysis.words and analysis.words[0].pos != "ENGLISH":
            pass  # a single function word the learner chose to study ("pero"): keep it
        elif analysis.kind == "WORD" or not analysis.words:
            return []
    if analysis.kind == "WORD":
        head = analysis.head
        entry_id = ensure_word_entry(conn, user_id, ensure_lexeme(conn, head.lemma, head.pos), now)
        form = head.to_json()
        if parsed.meaning:
            form["meaning"] = parsed.meaning
        _form(conn, entry_id, head.surface, form, now)
        _link(conn, entry_id, concept_id, "TERM")
        if head.surface == head.lemma:
            _set_meaning(conn, entry_id, parsed.meaning)  # the meaning of the dictionary form itself
        return [entry_id]

    noun = names_a_noun(analysis)
    keep_phrase = keep_phrase and not noun
    ids: list[int] = []
    if keep_phrase:
        phrase_concept = _concept(conn, PHRASE_CATEGORY, analysis.text)
        phrase_id = _phrase_entry(conn, user_id, phrase_concept, analysis.text, now)
        _link(conn, phrase_id, concept_id, "TERM")
        _form(conn, phrase_id, analysis.text, {"words": [w.to_json() for w in analysis.words]}, now)
        _set_meaning(conn, phrase_id, parsed.meaning)
        ids.append(phrase_id)
    for word in analysis.content_words:
        entry_id = _word(conn, user_id, word, now)
        # Words of a kept phrase are linked through it; on their own they are the term.
        _link(conn, entry_id, phrase_concept if keep_phrase else concept_id, "IN_PHRASE" if keep_phrase else "TERM")
        if keep_phrase:
            _link(conn, entry_id, concept_id, "IN_PHRASE")
        ids.append(entry_id)
    if noun:
        _set_meaning(conn, ids[0], parsed.meaning)
    return ids


def add_manual(conn: sqlite3.Connection, verbs: VerbData, user_id: int, text: str, now: str | None = None,
               meaning: str | None = None) -> dict:
    """A word or phrase the learner added by hand. Read exactly like a study term ("quieres", "te extraño -
    I miss you", "phrase: ..."), so a form joins its dictionary entry (quieres -> querer). Hand-added
    entries are linked to a MANUAL concept, which no study session owns, so deleting a session never
    removes them. They start as new words: due now, no XP. Runs inside the caller's transaction.

    With a meaning, the text is the Spanish exactly as written."""
    now = now or db.utc_timestamp()
    parsed = ParsedTerm(text, meaning, None) if meaning else parse_term(text, verbs)
    if parsed.is_english:
        return {"text": text, "skipped": "It reads as English, so there is no Spanish to add."}
    newest = conn.execute("SELECT COALESCE(MAX(id), 0) FROM bank_entries WHERE user_id = ?", (user_id,)).fetchone()[0]
    concept_id = _concept(conn, MANUAL_CATEGORY, normalize(parsed.spanish))
    ids = ingest_term(conn, verbs, user_id, concept_id, text, now, meaning=meaning)
    if not ids:
        return {"text": text, "skipped": "Only grammar words, so there is nothing to add on its own."}
    row = conn.execute(f"{ENTRY_SELECT} WHERE e.id = ?", (ids[0],)).fetchone()
    return {"text": text, "entry_id": row["id"], "headword": row["headword"], "kind": row["kind"],
            "typed": normalize(parsed.spanish), "merged": ids[0] <= newest, "words": len(ids) - 1 if row["kind"] == "PHRASE" else 0}


def set_user_translation(conn: sqlite3.Connection, entry_id: int, meaning: str | None) -> None:
    """The learner's own meaning for an entry; None goes back to the dictionary's. The dictionary form can
    hold the meaning it was logged with as well, which would go on showing on the word's page."""
    conn.execute("UPDATE bank_entries SET user_translation = ? WHERE id = ?", (meaning, entry_id))
    conn.execute(
        "UPDATE bank_forms SET analysis_json = json_remove(analysis_json, '$.meaning') WHERE bank_entry_id = ?"
        " AND form = (SELECT l.lemma FROM bank_entries e JOIN lexemes l ON l.id = e.lexeme_id WHERE e.id = ?)",
        (entry_id, entry_id))


def remove_manual(conn: sqlite3.Connection, user_id: int, entry_id: int) -> bool:
    """Remove a hand-added entry (a typo, a word added by mistake). Refused (False) once a study session
    logged it: then it belongs to that session's history. A phrase takes its words along unless something
    else keeps them."""
    row = get_entry_row(conn, user_id, entry_id)
    if row is None:
        raise LookupError("Word not found.")
    if row["sessions_count"]:
        return False
    mine = "bank_entry_id IN (SELECT id FROM bank_entries WHERE user_id = ?)"
    with conn:
        if row["kind"] == "PHRASE":
            owned = [row["concept_id"]] + [r[0] for r in conn.execute(
                "SELECT b.concept_id FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id"
                " WHERE b.bank_entry_id = ? AND c.category = ?", (entry_id, MANUAL_CATEGORY))]
            for concept in owned:
                conn.execute(f"DELETE FROM bank_entry_concepts WHERE concept_id = ? AND {mine}", (concept, user_id))
        conn.execute("DELETE FROM bank_entries WHERE id = ?", (entry_id,))
        conn.execute("DELETE FROM bank_entries WHERE user_id = ? AND NOT EXISTS"
                     " (SELECT 1 FROM bank_entry_concepts b WHERE b.bank_entry_id = bank_entries.id)", (user_id,))
    return True


def ingest_missing(conn: sqlite3.Connection, verbs: VerbData) -> int:
    """Backfill: every logged term that isn't in the bank yet (terms saved before it existed)."""
    rows = conn.execute(
        "SELECT ss.user_id, st.concept_id, st.original_text, st.meaning, ss.created_at FROM study_terms st"
        " JOIN study_sessions ss ON ss.id = st.study_session_id"
        " WHERE NOT EXISTS (SELECT 1 FROM bank_entry_concepts b WHERE b.concept_id = st.concept_id)"
        " ORDER BY st.id"
    ).fetchall()
    with conn:
        for r in rows:
            ingest_term(conn, verbs, r["user_id"], r["concept_id"], r["original_text"], r["created_at"],
                        meaning=r["meaning"])
    return len(rows)


def reparse_all(conn: sqlite3.Connection, verbs: VerbData) -> int:
    """One-time repair after term parsing arrived: re-read every logged term, so labels, English
    meanings and English words typed into term boxes stop being word-bank entries. Practice history
    is kept: word entries are the same rows, a re-created phrase inherits the counts of the one it
    replaces, and only untested, now-unused entries are removed. Returns how many terms were read."""
    changed = 0
    with conn:
        terms = conn.execute(
            "SELECT DISTINCT ss.user_id, st.concept_id, st.original_text, st.meaning, ss.created_at FROM study_terms st"
            " JOIN study_sessions ss ON ss.id = st.study_session_id ORDER BY st.id"
        ).fetchall()
        for t in terms:
            # Every term, not only the ones that read differently now: older phrases also move to the
            # current shape (a phrase owns its own concept), so logging one again can't duplicate it.
            old = [r["bank_entry_id"] for r in conn.execute(
                "SELECT bank_entry_id FROM bank_entry_concepts WHERE concept_id = ?", (t["concept_id"],))]
            old_kinds = {r["id"]: r["kind"] for r in conn.execute(
                f"SELECT id, kind FROM bank_entries WHERE id IN ({','.join('?' * len(old))})", old)} if old else {}
            conn.execute("DELETE FROM bank_entry_concepts WHERE concept_id = ?", (t["concept_id"],))
            new = ingest_term(conn, verbs, t["user_id"], t["concept_id"], t["original_text"], t["created_at"],
                              meaning=t["meaning"])
            new_phrase = next((i for i in new if conn.execute(
                "SELECT kind FROM bank_entries WHERE id = ?", (i,)).fetchone()["kind"] == "PHRASE"), None)
            for entry_id, kind in old_kinds.items():
                if entry_id in new:
                    continue
                if kind == "PHRASE" and new_phrase:
                    _merge_stats(conn, new_phrase, entry_id)
            changed += 1
        # Entries nothing points at any more (the English words, the raw "phrase: ... - ..." entries).
        conn.execute(
            "DELETE FROM bank_entries WHERE NOT EXISTS (SELECT 1 FROM bank_entry_concepts b WHERE b.bank_entry_id = bank_entries.id)"
            " AND hits + partials + misses = 0"
        )
        # Phrase entries that lost their links but had practice history were merged above; drop them too.
        conn.execute(
            "DELETE FROM bank_entries WHERE kind = 'PHRASE' AND NOT EXISTS"
            " (SELECT 1 FROM bank_entry_concepts b WHERE b.bank_entry_id = bank_entries.id)"
        )
    return changed


def _reread(saved: dict, now: WordAnalysis) -> dict | None:
    """A saved verb reading brought up to date, or None if it still stands."""
    if saved.get("pos") != "VERB" or saved["lemma"] == now.lemma:
        return None
    if saved["lemma"] not in now.alternatives and now.pos != "FUNCTION":
        return None
    return {**saved, **now.to_json()}


def regroup_forms(conn: sqlite3.Connection, verbs: VerbData) -> int:
    """One-time repair after the reading of shared forms improved ("eres" isn't erar, "tarde" isn't tardar):
    forms move to the word they belong to, each place they were logged judged on its own. Practice history
    and quiz answers go along. Returns how many forms moved."""
    if not verbs.available:
        return 0
    moved = 0
    with conn:
        forms = conn.execute(
            "SELECT f.bank_entry_id, f.form, f.analysis_json, f.first_seen_at, e.kind, e.user_id, e.created_at,"
            " e.user_translation FROM bank_forms f JOIN bank_entries e ON e.id = f.bank_entry_id").fetchall()
        for f in forms:
            entry_id, form, saved = f["bank_entry_id"], f["form"], json.loads(f["analysis_json"])
            if f["kind"] == "PHRASE":
                words = saved.get("words", [])
                now = analyze(form, verbs, f["user_translation"]).words
                reread = [_reread(w, n) or w for w, n in zip(words, now)] if len(words) == len(now) else words
                if reread != words:
                    conn.execute("UPDATE bank_forms SET analysis_json = ? WHERE bank_entry_id = ? AND form = ?",
                                 (json.dumps({**saved, "words": reread}, ensure_ascii=False), entry_id, form))
                continue
            moved += _regroup_word_form(conn, verbs, f, saved)
    return moved


def _regroup_word_form(conn, verbs: VerbData, f: sqlite3.Row, saved: dict) -> bool:
    entry_id, form = f["bank_entry_id"], f["form"]
    others = {r["form"] for r in conn.execute("SELECT form FROM bank_forms WHERE bank_entry_id = ?", (entry_id,))} - {form}
    logged = [(r["concept_id"], r["role"], parse_term(r["token"], verbs)) for r in conn.execute(
        "SELECT b.concept_id, b.role, c.token FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id"
        " WHERE b.bank_entry_id = ?", (entry_id,))]
    logged = [(concept, role, p) for concept, role, p in logged if form in tokens(p.spanish)]
    meaning = saved.get("meaning") or f["user_translation"] or ""
    if not saved.get("meaning") and meaning.casefold().startswith("to "):
        meaning = ""  # what the infinitive means, which says nothing about this form
    phrases = {r["phrase_text"]: r["user_translation"] for r in conn.execute(
        "SELECT phrase_text, user_translation FROM bank_entries WHERE user_id = ? AND kind = 'PHRASE'", (f["user_id"],))}
    going, word = [], None
    for concept, role, parsed in logged or [(None, None, ParsedTerm(form, None, None))]:
        said = parsed.meaning or phrases.get(normalize(parsed.spanish)) or meaning
        reading = next(w for w in analyze(parsed.spanish, verbs, said).words if w.surface == form)
        if better := _reread(saved, reading):
            word = better
            going.append((concept, role, tokens(parsed.spanish)))
    if word is None:
        return False

    target = ensure_word_entry(conn, f["user_id"], ensure_lexeme(conn, word["lemma"], word["pos"]), f["created_at"])
    if target == entry_id:
        return False
    _form(conn, target, form, word, f["first_seen_at"])
    if form == word["lemma"]:
        _set_meaning(conn, target, saved.get("meaning"))
    for concept, role, words in going:
        if concept is None:
            continue
        _link(conn, target, concept, role)
        if not others & set(words):
            conn.execute("DELETE FROM bank_entry_concepts WHERE bank_entry_id = ? AND concept_id = ?", (entry_id, concept))
    if len(going) < len(logged):
        return True  # also logged somewhere it really is the verb
    conn.execute("DELETE FROM bank_forms WHERE bank_entry_id = ? AND form = ?", (entry_id, form))
    if not others:
        if (word["pos"] != "VERB" or saved["lemma"] == "ir") and (f["user_translation"] or "").casefold().startswith("to "):
            conn.execute("UPDATE bank_entries SET user_translation = NULL WHERE id = ?", (entry_id,))  # the infinitive's
        _absorb(conn, target, entry_id)
    return True


def _absorb(conn, target: int, source: int) -> None:
    """The emptied entry goes, and everything about it lives on in the other."""
    conn.execute("INSERT OR IGNORE INTO bank_entry_concepts (bank_entry_id, concept_id, role)"
                 " SELECT ?, concept_id, role FROM bank_entry_concepts WHERE bank_entry_id = ?", (target, source))
    _inherit(conn, target, source)
    conn.execute("DELETE FROM bank_entries WHERE id = ?", (source,))


def _inherit(conn, target: int, source: int) -> None:
    """The practice history of one entry becomes the other's, and so do the answers it came from."""
    conn.execute(
        "UPDATE concept_evidence SET concept_id = (SELECT concept_id FROM bank_entries WHERE id = ?)"
        " WHERE concept_id = (SELECT concept_id FROM bank_entries WHERE id = ?) AND assessment_item_id IN"
        " (SELECT i.id FROM assessment_items i JOIN assessments a ON a.id = i.assessment_id"
        "  WHERE a.user_id = (SELECT user_id FROM bank_entries WHERE id = ?))", (target, source, source))
    conn.execute("UPDATE bank_entries SET (box, due_at, last_tested_at, last_outcome) ="
                 " (SELECT box, due_at, last_tested_at, last_outcome FROM bank_entries WHERE id = ?)"
                 " WHERE id = ? AND last_tested_at IS NULL"
                 " AND (SELECT last_tested_at FROM bank_entries WHERE id = ?) IS NOT NULL", (source, target, source))
    _merge_stats(conn, target, source)
    conn.execute("UPDATE assessment_items SET bank_entry_id = ? WHERE bank_entry_id = ?", (target, source))


def _heirs(conn, lost: list[int], linked: dict[int, str], new: list[int], old_words: list[str],
           new_words: list[str]) -> dict[int, int]:
    """Who takes over the history of each entry a correction removes. The logged term's own entry goes to the
    corrected term's. A word in a phrase goes to the new word it was a misspelling of, or else to the one that
    took its place, or else to a word like it that was there all along. Several can share an heir: kiero and
    kieres are both querer."""
    def spots(entry_id: int, words: list[str]) -> list[int]:
        met = {r["form"] for r in conn.execute("SELECT form FROM bank_forms WHERE bank_entry_id = ?", (entry_id,))}
        return [i for i, w in enumerate(words) if w in met]

    now_at = {spot: i for i in new for spot in spots(i, new_words)}
    gained = {i for i in new[1:] if i not in linked}
    heirs = {i: new[0] for i in lost if linked[i] == "TERM"}
    words = [i for i in lost if i not in heirs]
    for i in words:
        was_at = spots(i, old_words)
        alike = sorted(((new_words[b] not in old_words, ratio, a == b, b) for a in was_at for b in now_at
                        if (ratio := SequenceMatcher(None, plain(old_words[a]), plain(new_words[b])).ratio()) >= 0.6),
                       reverse=True)
        same_place = [now_at[a] for a in was_at if now_at.get(a) in gained] if len(old_words) == len(new_words) else []
        if alike and alike[0][0]:
            heirs[i] = now_at[alike[0][3]]
        elif same_place:
            heirs[i] = same_place[0]
        elif len(words) == len(gained) == 1:
            heirs[i] = next(iter(gained))
        elif alike:
            heirs[i] = now_at[alike[0][3]]
    return heirs


def correct_term(conn: sqlite3.Connection, verbs: VerbData, user_id: int, old_concept: int, new_concept: int,
                 text: str, now: str, meaning: str | None, *, keep_phrase: bool = True) -> list[int]:
    """A logged term was corrected, and study_terms already says so. File it again, and drop what only the
    mistake had added, moving its practice history to what replaced it. Runs inside the caller's transaction.
    Returns the entries the term has now. An empty list means nothing could be filed: the caller must roll back."""
    linked = {r["bank_entry_id"]: r["role"] for r in conn.execute(
        "SELECT bank_entry_id, role FROM bank_entry_concepts b JOIN bank_entries e ON e.id = b.bank_entry_id"
        " WHERE b.concept_id = ? AND e.user_id = ?", (old_concept, user_id))}
    old = set(linked)
    new = ingest_term(conn, verbs, user_id, new_concept, text, now, keep_phrase=keep_phrase, meaning=meaning)
    if not new:
        return []
    old_words = tokens(conn.execute("SELECT token FROM concepts WHERE id = ?", (old_concept,)).fetchone()["token"])
    new_words = tokens(text)

    # Which entries go depends on every other place they were logged, so try it and look.
    conn.execute("SAVEPOINT trial")
    forget_terms(conn, user_id, [old_concept])
    kept = {r[0] for r in conn.execute("SELECT id FROM bank_entries WHERE user_id = ?", (user_id,))}
    conn.execute("ROLLBACK TO trial")
    conn.execute("RELEASE trial")
    heirs = _heirs(conn, sorted(old - kept), linked, new, old_words, new_words)
    for source, heir in heirs.items():
        row = conn.execute("SELECT e.user_translation, l.lemma FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
                           " WHERE e.id = ?", (heir,)).fetchone()
        _inherit(conn, heir, source)
        # Filing the term gave it its meaning. What a mistaken form meant ("I would like") isn't what querer means.
        if heir == new[0] or row["lemma"] not in new_words:
            conn.execute("UPDATE bank_entries SET user_translation = ? WHERE id = ?", (row["user_translation"], heir))
    forget_terms(conn, user_id, [old_concept])

    # A word that stays may still list the mistake among the forms met.
    for entry_id in old & kept:
        logged = {w for r in conn.execute(
            "SELECT c.token FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id WHERE b.bank_entry_id = ?",
            (entry_id,)) for w in tokens(r["token"])}
        for form in set(old_words) - logged:
            conn.execute("DELETE FROM bank_forms WHERE bank_entry_id = ? AND form = ?", (entry_id, form))
    return new


def only_from(conn: sqlite3.Connection, user_id: int, entry_id: int, term_id: int) -> bool:
    """Whether this one logged term is all that put the entry in the bank."""
    return conn.execute(
        "SELECT 1 FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id"
        " WHERE b.bank_entry_id = ? AND (c.category = ? OR EXISTS"
        " (SELECT 1 FROM study_terms t JOIN study_sessions s ON s.id = t.study_session_id"
        "  WHERE t.concept_id = b.concept_id AND s.user_id = ? AND t.id != ?))",
        (entry_id, MANUAL_CATEGORY, user_id, term_id)).fetchone() is None


def saved_as_words(row: sqlite3.Row, text: str) -> bool:
    """Whether a term of several words was kept as its one content word: "te extraño" as extrañar. "la compra"
    is simply the noun with its article, and so is "el poder", though poder is a verb too."""
    words = tokens(text)
    return row["kind"] == "WORD" and len(words) > 1 and (
        row["pos"] == "VERB" and words[0] in ("la", "los", "las") or sum(w not in _ARTICLES for w in words) > 1)


def forget_terms(conn: sqlite3.Connection, user_id: int, concept_ids: list[int]) -> int:
    """A deleted session's terms leave the bank, unless another session logged them too. Phrases those
    terms made go with them, and so does any word nothing else points at. Runs inside the caller's
    transaction. Returns how many entries were removed."""
    if not concept_ids:
        return 0
    marks = ",".join("?" * len(concept_ids))
    still_logged = {r[0] for r in conn.execute(
        f"SELECT DISTINCT st.concept_id FROM study_terms st JOIN study_sessions ss ON ss.id = st.study_session_id"
        f" WHERE ss.user_id = ? AND st.concept_id IN ({marks})", (user_id, *concept_ids))}
    gone = [c for c in concept_ids if c not in still_logged]
    if not gone:
        return 0
    marks = ",".join("?" * len(gone))
    mine = "bank_entry_id IN (SELECT id FROM bank_entries WHERE user_id = ?)"
    conn.execute(f"DELETE FROM bank_entry_concepts WHERE concept_id IN ({marks}) AND {mine}", (*gone, user_id))
    # A phrase no logged term points at any more: unlink its words from it, then drop it.
    orphans = conn.execute(
        "SELECT id, concept_id FROM bank_entries e WHERE user_id = ? AND kind = 'PHRASE' AND NOT EXISTS"
        " (SELECT 1 FROM bank_entry_concepts b WHERE b.bank_entry_id = e.id AND b.role = 'TERM')", (user_id,)
    ).fetchall()
    for o in orphans:
        conn.execute(f"DELETE FROM bank_entry_concepts WHERE concept_id = ? AND {mine}", (o["concept_id"], user_id))
    removed = conn.execute(
        "DELETE FROM bank_entries WHERE user_id = ? AND NOT EXISTS"
        " (SELECT 1 FROM bank_entry_concepts b WHERE b.bank_entry_id = bank_entries.id)", (user_id,)
    ).rowcount
    return removed


def redirect_lexeme(conn: sqlite3.Connection, from_id: int, to_lemma: str, pos: str | None) -> int:
    """maletas turned out to be a form of maleta: move every bank entry over and remember the redirect."""
    to_id = ensure_lexeme(conn, to_lemma, pos)
    if to_id == from_id:
        return to_id
    for entry in conn.execute("SELECT id, user_id, created_at FROM bank_entries WHERE lexeme_id = ?", (from_id,)).fetchall():
        target = ensure_word_entry(conn, entry["user_id"], to_id, entry["created_at"])
        for table, key in (("bank_entry_concepts", "concept_id"), ("bank_forms", "form")):
            conn.execute(
                f"UPDATE OR IGNORE {table} SET bank_entry_id = ? WHERE bank_entry_id = ?", (target, entry["id"])
            )
        _inherit(conn, target, entry["id"])
        conn.execute("DELETE FROM bank_entries WHERE id = ?", (entry["id"],))
    conn.execute("UPDATE lexemes SET redirect_lexeme_id = ?, enrich_status = 'ok' WHERE id = ?", (to_id, from_id))
    return to_id


def _merge_stats(conn, target: int, source: int) -> None:
    conn.execute(
        "UPDATE bank_entries SET hits = bank_entries.hits + s.hits, partials = bank_entries.partials + s.partials,"
        " misses = bank_entries.misses + s.misses,"
        " created_at = MIN(bank_entries.created_at, s.created_at),"
        " user_translation = COALESCE(bank_entries.user_translation, s.user_translation),"
        " note = COALESCE(bank_entries.note, s.note)"
        " FROM (SELECT hits, partials, misses, created_at, user_translation, note FROM bank_entries WHERE id = ?) AS s"
        " WHERE bank_entries.id = ?",
        (source, target),
    )


# ---------------------------------------------------------------- reads


def strength(row: sqlite3.Row) -> str:
    if row["hits"] + row["partials"] + row["misses"] == 0:
        return "new"
    if row["last_outcome"] in ("MISS", "PARTIAL"):
        return "weak"
    return "strong" if row["box"] >= 4 else "learning"


def senses(row: sqlite3.Row) -> list[dict]:
    return json.loads(row["senses_json"]) if row["senses_json"] else []


def translation(row: sqlite3.Row) -> str | None:
    if row["user_translation"]:
        return row["user_translation"]
    if row["kind"] == "PHRASE":
        return row["auto_translation"]
    for entry in senses(row):
        if entry.get("senses"):
            return entry["senses"][0]["gloss"]
    return None


def lookup_status(row: sqlite3.Row) -> str:
    return row["translation_status"] if row["kind"] == "PHRASE" else (row["enrich_status"] or "pending")


ENTRY_SELECT = (
    "SELECT e.*, l.lemma, l.pos, l.senses_json, l.enrich_status,"
    " COALESCE(l.lemma, e.phrase_text) AS headword,"
    " (SELECT COUNT(DISTINCT st.study_session_id) FROM bank_entry_concepts b"
    "    JOIN study_terms st ON st.concept_id = b.concept_id WHERE b.bank_entry_id = e.id) AS sessions_count,"
    " (SELECT MAX(ss.created_at) FROM bank_entry_concepts b JOIN study_terms st ON st.concept_id = b.concept_id"
    "    JOIN study_sessions ss ON ss.id = st.study_session_id WHERE b.bank_entry_id = e.id) AS last_seen_at,"
    " EXISTS (SELECT 1 FROM bank_entry_concepts b JOIN concepts c ON c.id = b.concept_id"
    "    WHERE b.bank_entry_id = e.id AND b.role = 'TERM' AND c.category = 'MANUAL') AS added_manually"
    " FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id"
)


def summary(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    forms = [r["form"] for r in conn.execute(
        "SELECT form FROM bank_forms WHERE bank_entry_id = ? ORDER BY first_seen_at, form", (row["id"],))]
    return {
        "id": row["id"], "kind": row["kind"], "headword": row["headword"], "pos": row["pos"],
        "translation": translation(row), "lookup_status": lookup_status(row),
        "forms_seen": [f for f in forms if f != row["headword"]] if row["kind"] == "WORD" else [],
        "strength": strength(row), "sessions_count": row["sessions_count"],
        "created_at": row["created_at"], "last_seen_at": row["last_seen_at"],
        "due_at": row["due_at"], "added_manually": bool(row["added_manually"]),
    }


def list_entries(conn: sqlite3.Connection, user_id: int, q: str = "", kind: str | None = None,
                 sort: str = "recent", limit: int = 50, offset: int = 0,
                 verbs: VerbData | None = None) -> tuple[int, list[dict]]:
    """With a query, every summary says which form matched (matched_form) when it wasn't the headword:
    searching "quieres" finds querer. A one-word query that is any form of a verb in the bank finds that
    verb even if the form was never logged ("quieren" -> querer)."""
    where, args = ["e.user_id = ?"], [user_id]
    if kind:
        where.append("e.kind = ?")
        args.append(kind)
    term = normalize(q)
    infinitives: list[str] = []
    if term:
        like = f"%{plain(term)}%"
        conn.create_function("PLAIN", 1, plain, deterministic=True)
        if verbs and len(tokens(term)) == 1:
            infinitives = list(dict.fromkeys(verbs.infinitives_for(term)))
        verb_match = f" OR l.lemma IN ({','.join('?' * len(infinitives))})" if infinitives else ""
        where.append(
            "(PLAIN(COALESCE(l.lemma, e.phrase_text)) LIKE ? OR PLAIN(COALESCE(e.user_translation, '')) LIKE ?"
            " OR PLAIN(COALESCE(e.auto_translation, '')) LIKE ? OR LOWER(COALESCE(l.senses_json, '')) LIKE ?"
            f" OR EXISTS (SELECT 1 FROM bank_forms f WHERE f.bank_entry_id = e.id AND PLAIN(f.form) LIKE ?){verb_match})"
        )
        args += [like] * 5 + infinitives
    order = {
        "recent": "COALESCE(last_seen_at, e.created_at) DESC, e.id DESC",
        "alpha": "headword COLLATE NOCASE",
        "weak": "CASE WHEN e.last_outcome IN ('MISS','PARTIAL') THEN 0 WHEN e.last_outcome IS NULL THEN 1 ELSE 2 END, e.box, e.id DESC",
    }.get(sort, "COALESCE(last_seen_at, e.created_at) DESC, e.id DESC")
    clause = " WHERE " + " AND ".join(where)
    total = conn.execute(
        f"SELECT COUNT(*) FROM bank_entries e LEFT JOIN lexemes l ON l.id = e.lexeme_id{clause}", args
    ).fetchone()[0]
    rows = conn.execute(f"{ENTRY_SELECT}{clause} ORDER BY {order} LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
    own = [(r[0], tokens(r[0])) for r in conn.execute(
        "SELECT st.sentence_text FROM study_sentences st JOIN study_sessions ss ON ss.id = st.study_session_id"
        " WHERE ss.user_id = ? ORDER BY st.id DESC", (user_id,))]
    out = []
    for r in rows:
        s = summary(conn, r)
        s["sentence"] = _own_sentence(verbs, r, s["forms_seen"], own)
        s["matched_form"] = _matched_form(conn, r, term, infinitives) if term else None
        out.append(s)
    return total, out


def _own_sentence(verbs: VerbData | None, row: sqlite3.Row, met: list[str], own: list[tuple[str, list[str]]]) -> str | None:
    """Their newest sentence with this word: in a form they logged if there is one, in any form if not."""
    if row["kind"] == "PHRASE":
        needle = f" {' '.join(tokens(row['phrase_text']))} "
        return next((text for text, words in own if needle in f" {' '.join(words)} "), None)
    logged = {row["lemma"], *met}
    found = next((text for text, words in own if logged & set(words)), None)
    if found or not verbs or not own:
        return found
    forms = _all_forms(verbs, row, met) - FUNCTION_WORDS
    return next((text for text, words in own if forms & set(words)), None)


def _matched_form(conn: sqlite3.Connection, row: sqlite3.Row, term: str, infinitives: list[str]) -> str | None:
    """The form the search found inside a word entry, when it isn't the headword itself."""
    if row["kind"] != "WORD" or plain(term) in plain(row["headword"]):
        return None
    forms = [r[0] for r in conn.execute("SELECT form FROM bank_forms WHERE bank_entry_id = ? ORDER BY first_seen_at",
                                        (row["id"],))]
    if term in forms or row["lemma"] in infinitives:
        return term
    return next((f for f in forms if plain(term) in plain(f) and f != row["headword"]), None)


def counts(conn: sqlite3.Connection, user_id: int) -> dict[str, int]:
    out = {"WORD": 0, "PHRASE": 0}
    for r in conn.execute("SELECT kind, COUNT(*) AS n FROM bank_entries WHERE user_id = ? GROUP BY kind", (user_id,)):
        out[r["kind"]] = r["n"]
    return out


def get_entry_row(conn: sqlite3.Connection, user_id: int, entry_id: int) -> sqlite3.Row | None:
    return conn.execute(f"{ENTRY_SELECT} WHERE e.id = ? AND e.user_id = ?", (entry_id, user_id)).fetchone()


def conjugation_table(verbs: VerbData, infinitive: str, seen: set[str]) -> dict | None:
    table = verbs.table(infinitive)
    if not table:
        return None
    rows = []
    for key in TENSES:
        cells = table["tenses"].get(key)
        if not cells:
            continue
        rows.append({
            "tense": key, "label": TENSES[key]["label"], "mood": TENSES[key]["mood"], "when": TENSES[key]["when"],
            "core": key in CORE_TENSES,
            "cells": {p: cells.get(p, []) for p in PERSONS},
            "irregular": {p: odd for p in PERSONS
                          if (odd := [f for f in cells.get(p, []) if is_irregular(infinitive, key, p, f)])},
        })
    return {
        "infinitive": infinitive,
        "persons": [{"key": k, "label": v["label"], "who": v["who"]} for k, v in PERSONS.items()],
        "rows": rows, "gerund": table.get("ger", []), "participle": table.get("part", []),
        "irregular": [f for key in ("ger", "part") for f in table.get(key, []) if is_irregular(infinitive, key, None, f)],
        "seen": sorted(seen),
    }


def _met_irregular(verbs: VerbData, infinitive: str, form: str, analysis: dict) -> bool:
    """Whether a form is irregular however it is read. With pronouns on the end ("dime"), the verb in it is judged."""
    table = verbs.table(infinitive)
    readings = analysis.get("forms", [])
    if not table or not readings:
        return False
    bare = plain(form).removesuffix(plain("".join(analysis.get("clitics", []))))

    def odd(tense: str, person: str | None) -> bool:
        cell = table["tenses"].get(tense, {}).get(person, []) if person else table.get(tense, [])
        return any(is_irregular(infinitive, tense, person, f) for f in cell if plain(f) == bare)

    return all(odd(r["tense"], r["person"]) for r in readings)


def _all_forms(verbs: VerbData, row: sqlite3.Row, seen: list[str]) -> set[str]:
    forms = set(seen)
    if row["kind"] == "WORD":
        forms.add(row["lemma"])
        table = verbs.table(row["lemma"]) if row["pos"] == "VERB" else None
        if table:
            for cells in table["tenses"].values():
                for values in cells.values():
                    forms.update(values)
            forms.update(table.get("ger", []) + table.get("part", []))
    return forms


FORM_SENTENCES = 3  # sentences shown under each form the learner has met


def detail(conn: sqlite3.Connection, verbs: VerbData, user_id: int, entry_id: int) -> dict | None:
    row = get_entry_row(conn, user_id, entry_id)
    if row is None:
        return None
    out = summary(conn, row)
    form_rows = conn.execute("SELECT form, analysis_json FROM bank_forms WHERE bank_entry_id = ? ORDER BY first_seen_at",
                             (entry_id,)).fetchall()
    forms = []
    for f in form_rows:
        analysis = json.loads(f["analysis_json"])
        if row["kind"] == "PHRASE":
            continue
        forms.append({
            "form": f["form"],
            "meaning": analysis.get("meaning"),
            "analyses": [describe_form(m["tense"], m["person"]) for m in analysis.get("forms", [])],
            "clitics": analysis.get("clitics", []),
            "also": analysis.get("alternatives", []),
            "irregular": row["pos"] == "VERB" and _met_irregular(verbs, row["lemma"], f["form"], analysis),
        })
    seen = [f["form"] for f in form_rows]
    out["forms"] = forms
    out["senses"] = senses(row) if row["kind"] == "WORD" else []
    out["user_translation"] = row["user_translation"]
    out["note"] = row["note"]
    out["auto_translation"] = row["auto_translation"]
    out["conjugation"] = (conjugation_table(verbs, row["lemma"], set(seen))
                          if row["kind"] == "WORD" and row["pos"] == "VERB" else None)
    out["examples"] = [dict(r) for r in conn.execute(
        "SELECT es_text AS es, en_text AS en, source FROM example_sentences WHERE lexeme_id = ?"
        " ORDER BY LENGTH(es_text), id LIMIT 10", (row["lexeme_id"],))] if row["kind"] == "WORD" else []

    # The learner's own sentences that use this word or phrase, and for each form met, the sentences
    # (yours first, then dictionary examples) that use that exact form.
    if row["kind"] == "PHRASE":
        targets = {tuple(tokens(row["phrase_text"]))}
    else:
        # "para" is a form of parar, but in a sentence it is nearly always the little word.
        targets = {(f,) for f in (_all_forms(verbs, row, seen) - FUNCTION_WORDS) | set(seen) | {row["lemma"]}}
    mine = []
    per_form: dict[str, list[dict]] = {f["form"]: [] for f in forms}
    for s in conn.execute(
        "SELECT st.sentence_text, ss.id AS session_id, ss.created_at, ss.context_text FROM study_sentences st"
        " JOIN study_sessions ss ON ss.id = st.study_session_id WHERE ss.user_id = ? ORDER BY ss.id DESC",
        (user_id,),
    ):
        text = s["sentence_text"]
        words = tokens(text)
        parts = cut(text, targets)
        if any(p["hit"] for p in parts) and len(mine) < 10:
            mine.append({**dict(s), "parts": parts})
        for form, found in per_form.items():
            if len(found) < FORM_SENTENCES and form in words:
                found.append({"es": text, "en": None, "source": "YOURS"})
    out["your_sentences"] = mine
    for ex in out["examples"]:
        words = set(tokens(ex["es"]))
        for form, found in per_form.items():
            if len(found) < FORM_SENTENCES and form in words:
                found.append({"es": ex["es"], "en": ex["en"], "source": ex["source"]})
    for f in forms:
        f["sentences"] = per_form[f["form"]]

    out["sessions"] = [dict(r) for r in conn.execute(
        "SELECT DISTINCT ss.id, ss.created_at, ss.activity_type, ss.context_text FROM bank_entry_concepts b"
        " JOIN study_terms st ON st.concept_id = b.concept_id JOIN study_sessions ss ON ss.id = st.study_session_id"
        " WHERE b.bank_entry_id = ? AND ss.user_id = ? ORDER BY ss.id DESC LIMIT 20", (entry_id, user_id))]

    out["breakdown"] = _breakdown(conn, user_id, form_rows, row) if row["kind"] == "PHRASE" else []

    if row["kind"] == "PHRASE":
        related = conn.execute(
            f"{ENTRY_SELECT} WHERE e.user_id = ? AND e.kind = 'WORD' AND e.id IN ("
            " SELECT bank_entry_id FROM bank_entry_concepts WHERE concept_id = ? AND role = 'IN_PHRASE')",
            (user_id, row["concept_id"]),
        ).fetchall()
        out["words"] = [summary(conn, r) for r in related]
        out["phrases"] = []
    else:
        related = conn.execute(
            f"{ENTRY_SELECT} WHERE e.user_id = ? AND e.kind = 'PHRASE' AND e.concept_id IN ("
            " SELECT concept_id FROM bank_entry_concepts WHERE bank_entry_id = ? AND role = 'IN_PHRASE')",
            (user_id, entry_id),
        ).fetchall()
        out["phrases"] = [summary(conn, r) for r in related]
        out["words"] = []

    out["results"] = [dict(r) for r in conn.execute(
        "SELECT ce.outcome, ce.modality, ce.created_at FROM concept_evidence ce"
        " WHERE ce.evidence_type = 'ASSESSMENT' AND (ce.concept_id = ? OR ce.concept_id IN ("
        "   SELECT concept_id FROM bank_entry_concepts WHERE bank_entry_id = ? AND role = 'TERM'))"
        " ORDER BY ce.id DESC LIMIT 20", (row["concept_id"], entry_id))]
    out["stats"] = {"hits": row["hits"], "partials": row["partials"], "misses": row["misses"], "box": row["box"]}

    sources = []
    if out["senses"]:
        sources.append(ATTRIBUTION["WIKTIONARY"])
    if any(e["source"] == "TATOEBA" for e in out["examples"]):
        sources.append(ATTRIBUTION["TATOEBA"])
    if row["kind"] == "PHRASE" and row["auto_translation"] and not row["user_translation"]:
        sources.append(ATTRIBUTION["MYMEMORY"])  # only when the machine translation is the one shown
    if row["kind"] == "PHRASE" and any(w["entry_id"] and w["translation"] for w in out["breakdown"]):
        sources.append(ATTRIBUTION["WIKTIONARY"])
    if out["conjugation"]:
        sources.append("Conjugations generated with verbecc (LGPL-3.0)")
    out["attribution"] = sources
    return out


def _breakdown(conn: sqlite3.Connection, user_id: int, form_rows, row) -> list[dict]:
    """The phrase read word by word: each word's dictionary form, meaning and, for verbs, who and when.
    This is what makes a phrase page as useful as a word page."""
    words = []
    for f in form_rows:
        if f["form"] == row["phrase_text"]:
            words = json.loads(f["analysis_json"]).get("words", [])
    out = []
    for w in words:
        item = {"surface": w["surface"], "lemma": w["lemma"], "pos": w["pos"], "entry_id": None,
                "translation": None, "readings": []}
        if w["pos"] == "FUNCTION":
            item["translation"] = FUNCTION_GLOSS.get(w["surface"])
        elif w["pos"] != "ENGLISH":
            # Follow a dictionary redirect: "última" is filed under "último".
            lemma = conn.execute(
                "SELECT COALESCE(r.lemma, l.lemma) FROM lexemes l LEFT JOIN lexemes r ON r.id = l.redirect_lexeme_id"
                " WHERE l.language_code = ? AND l.lemma = ?", (LANGUAGE, w["lemma"])).fetchone()
            item["lemma"] = lemma[0] if lemma else w["lemma"]
            entry = conn.execute(
                f"{ENTRY_SELECT} WHERE e.user_id = ? AND e.kind = 'WORD' AND l.lemma = ?", (user_id, item["lemma"])
            ).fetchone()
            if entry:
                item["entry_id"] = entry["id"]
                item["translation"] = translation(entry)
                item["pos"] = entry["pos"] or w["pos"]
            item["readings"] = [describe_form(m["tense"], m["person"]) for m in w.get("forms", [])]
        out.append(item)
    return out


def now_ts() -> str:
    return db.utc_timestamp(datetime.now(timezone.utc))
