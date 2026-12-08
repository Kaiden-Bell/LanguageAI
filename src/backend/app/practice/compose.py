"""Build a quiz from the word bank: pick entries, choose varied question types, save the attempt.

Instant and model-free. The only model-graded type is WRITE, and a quiz carries at most one of them
unless the learner asked for sentence practice.
"""

import json
import random
import sqlite3
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from .. import db, rules
from ..lexicon.verbs import VerbData
from .context import EntryCtx, load_entries
from .select import pick
from .templates import BUILDERS, LISTENING_TYPES, MODALITY, SPEAKING_TYPES, Item, Pool

FOCUS_TYPES: dict[str, set[str]] = {
    "MIXED": set(BUILDERS),
    "SENTENCES": {"WRITE"},  # the Level 1 quiz: free sentences, graded by the model
    "READING": {t for t, m in MODALITY.items() if m == "READING"},
    "LISTENING": set(LISTENING_TYPES),
    "WRITING": {"CONJUGATE", "CLOZE", "SCRAMBLE", "WRITE"},
    "VOCABULARY": {"MEANING_MC", "REVERSE_MC", "CLOZE"},
    "GRAMMAR": {"FORM_ID", "CONJUGATE", "CLOZE", "SCRAMBLE"},
    "SPEAKING": set(SPEAKING_TYPES),
}
MIN_ITEMS = 3


class NotEnoughMaterial(Exception):
    pass


class NeedsModel(Exception):
    """Sentence practice was asked for while the model is down."""


class NeedsSpeech(Exception):
    """Speaking practice was asked for while speaking is off or the speech service is down."""


def _candidate_passes(entries: list[EntryCtx], now: datetime, n: int, rng: random.Random,
                      period_days: int | None, per_entry: int) -> Iterator[tuple[list[EntryCtx], bool]]:
    """Relax variety within the selected period before trying older review words."""
    if period_days is None:
        groups = [entries]
    else:
        cutoff = db.utc_timestamp(now - timedelta(days=period_days))
        recent, other = [], []
        for entry in entries:
            if entry.last_seen_at and entry.last_seen_at >= cutoff:
                recent.append(entry)
            else:
                other.append(entry)
        groups = [recent, other]

    for group in groups:
        # A narrow focus may rule out many entries. Try the entire period before falling back.
        candidates = pick(group, now, n * 3 if period_days is None else len(group), rng)
        yield candidates, True
        for _ in range(per_entry):
            yield candidates, False


def choose_items(entries, *, n: int, focus: str, listening: bool, allow_write: bool, now: datetime,
                 rng: random.Random, only: set[str] | None = None, per_entry: int = 1,
                 speaking: bool = False, period_days: int | None = None) -> list[Item]:
    """per_entry > 1 lets an entry come back as a different question type in the same quiz. Guided
    units use it: new material needs several retrievals per session, review needs only one.
    speaking: questions answered by recording. Off unless the caller knows the learner turned it on
    and the speech service is up."""
    allowed = set(only) if only else set(FOCUS_TYPES[focus])
    if not listening:
        allowed -= LISTENING_TYPES
    if not speaking:
        allowed -= SPEAKING_TYPES
    if not allow_write:
        allowed.discard("WRITE")
    if not allowed:
        return []
    single = len(allowed) == 1
    max_per_type = n if single else 2
    max_write = n if focus == "SENTENCES" else 1

    pool = Pool(entries)
    used, by_modality, items, previous = Counter(), Counter(), [], None
    asked: Counter = Counter()  # questions per entry
    asked_types: set[tuple[int, str]] = set()
    # First pass keeps the quiz varied; the second lets entries that only fit an already-used type in,
    # so a small bank isn't turned away. An entry gets at most per_entry questions, each of a
    # different type: no padding.
    for candidates, strict in _candidate_passes(entries, now, n, rng, period_days, per_entry):
        for entry in candidates:
            if len(items) >= n:
                return items
            if asked[entry.id] >= per_entry:
                continue
            limit = max_per_type if strict else n
            options = [t for t in allowed
                       if used[t] < (max_write if t == "WRITE" else limit) and (single or not strict or t != previous)
                       and (entry.id, t) not in asked_types]
            # Spread skills first, then types; shuffle breaks ties so quizzes differ.
            rng.shuffle(options)
            options.sort(key=lambda t: (by_modality[MODALITY[t]], used[t]))
            for t in options:
                item = BUILDERS[t](entry, pool, rng)
                if item:
                    items.append(item)
                    asked[entry.id] += 1
                    asked_types.add((entry.id, t))
                    used[t] += 1
                    by_modality[item.modality] += 1
                    previous = t
                    break
    return items


def save(conn: sqlite3.Connection, user_id: int, items: list[Item], *, kind: str, focus: str,
         boss_attempt_id: int | None = None, stages: list[str | None] | None = None,
         unit_id: str | None = None) -> int:
    with conn:
        assessment_id = conn.execute(
            "INSERT INTO assessments (user_id, language_code, status, kind, focus, boss_attempt_id, unit_id)"
            " VALUES (?, 'es', 'GENERATED', ?, ?, ?, ?)",
            (user_id, kind, focus, boss_attempt_id, unit_id),
        ).lastrowid
        for i, item in enumerate(items):
            conn.execute(
                "INSERT INTO assessment_items (assessment_id, prompt, expected_criteria_json, item_type, modality,"
                " skill, stage, payload_json, answer_json, bank_entry_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    assessment_id, item.prompt,
                    json.dumps({"concepts": [{"id": item.entry.concept_id, "token": item.entry.token}]}, ensure_ascii=False),
                    item.item_type, item.modality, item.skill, stages[i] if stages else None,
                    json.dumps(item.payload, ensure_ascii=False), json.dumps(item.answer, ensure_ascii=False),
                    item.entry.id,
                ),
            )
    return assessment_id


def compose(conn: sqlite3.Connection, verbs: VerbData, user_id: int, *, kind: str = "QUICK", focus: str = "MIXED",
            listening: bool = True, model_ok: bool = True, n: int | None = None,
            rng: random.Random | None = None, now: datetime | None = None, speaking: bool = False,
            period_days: int | None = None) -> int:
    rng = rng or random.Random()
    now = now or datetime.now(timezone.utc)
    if focus == "SENTENCES" and not model_ok:
        raise NeedsModel("Sentence practice needs the local model, which is unavailable right now.")
    if focus == "SPEAKING" and not speaking:
        raise NeedsSpeech("Speaking practice needs speaking turned on in Settings and the speech service running.")
    n = n or (rules.SENTENCE_QUIZ_ITEMS if focus == "SENTENCES" else rules.QUIZ_ITEMS)
    entries = load_entries(conn, verbs, user_id)
    items = choose_items(entries, n=n, focus=focus, listening=listening,
                         allow_write=model_ok and kind == "QUICK", now=now, rng=rng, speaking=speaking,
                         period_days=period_days)
    if len(items) < min(MIN_ITEMS, n):
        if not entries:
            raise NotEnoughMaterial("Log a study session first: quizzes are built from the words you have studied.")
        raise NotEnoughMaterial(
            "Not enough material for this kind of quiz yet. Log a few more words, or try a mixed quiz."
        )
    return save(conn, user_id, items, kind=kind, focus=focus)


UNIT_QUESTIONS_PER_ENTRY = 3


def compose_unit(conn: sqlite3.Connection, verbs: VerbData, user_id: int, unit, *, listening: bool = True,
                 model_ok: bool = True, n: int | None = None, rng: random.Random | None = None,
                 now: datetime | None = None) -> int:
    """A quiz on one guided-study unit (curriculum/syllabus.py Unit): the learner's entries for the
    unit's key words, plus, for a unit about a tense other than the present, any verb drilled in
    that tense. Each entry may come back as up to three different question types."""
    from ..lexicon.grammar_terms import TENSES

    rng = rng or random.Random()
    now = now or datetime.now(timezone.utc)
    n = n or rules.QUIZ_ITEMS
    entries = load_entries(conn, verbs, user_id)
    finite = tuple(t for t in unit.tenses if t in TENSES)
    drills_tense = bool(unit.drilled_tenses)
    lemmas = set(unit.lemmas)
    if not lemmas and not finite:
        chosen = entries  # review and capstone units: everything
    else:
        chosen = [e for e in entries if (e.kind == "WORD" and e.token in lemmas) or (drills_tense and e.is_verb)]
    for e in chosen:
        if e.is_verb:
            e.focus_tenses = finite
    items = choose_items(chosen, n=n, focus="MIXED", listening=listening, allow_write=model_ok, now=now, rng=rng,
                         per_entry=UNIT_QUESTIONS_PER_ENTRY)
    if len(items) < min(MIN_ITEMS, n):
        raise NotEnoughMaterial(
            "Not enough of this unit's words in your word bank yet. Log the lesson with a few of its key words first."
        )
    return save(conn, user_id, items, kind="QUICK", focus="UNIT", unit_id=unit.id)
