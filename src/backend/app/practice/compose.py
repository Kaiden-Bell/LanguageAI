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
from .templates import BUILDERS, LISTENING_TYPES, MODALITY, SPEAKING_TYPES, Item, Pool, cloze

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
MIN_WARMUP_ITEMS = 1  # the first word ever saved already gets a rehearsal


class NotEnoughMaterial(Exception):
    pass


class NeedsModel(Exception):
    """Sentence practice was asked for while the model is down."""


class NeedsSpeech(Exception):
    """Speaking practice was asked for while speaking is off or the speech service is down."""


def _candidate_passes(entries: list[EntryCtx], now: datetime, n: int, rng: random.Random,
                      period_days: int | None) -> Iterator[tuple[list[EntryCtx], bool, bool]]:
    """Candidates, whether to keep the question types varied, and whether to allow a phrase next to its own
    words. Variety is relaxed within the selected period before trying older review words. A phrase and its
    words come together only when nothing else is left."""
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

    everything = []
    for group in groups:
        # A narrow focus may rule out many entries. Try the entire period before falling back.
        candidates = pick(group, now, n * 3 if period_days is None else len(group), rng)
        everything += candidates
        yield candidates, True, False
        yield candidates, False, False
    if period_days is None:
        # Leaving relatives out can use the shortlist up while other words are still waiting.
        everything = pick(entries, now, len(entries), rng)
        yield everything, False, False
    yield everything, False, True


def own_sentence(entries: list[EntryCtx], now: datetime, rng: random.Random) -> Item | None:
    """A gap in a sentence the learner saved, on the word most in need of review."""
    pool = Pool(entries)
    for entry in pick(entries, now, len(entries), rng):
        if item := cloze(entry, pool, rng, own=True):
            return item
    return None


def choose_items(entries, *, n: int, focus: str, listening: bool, allow_write: bool, now: datetime,
                 rng: random.Random, only: set[str] | None = None,
                 speaking: bool = False, period_days: int | None = None, first: Item | None = None) -> list[Item]:
    """first: a question already chosen to open with, counted in n.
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
    asked: set[int] = set()
    related: set[int] = set()
    if first:
        items.append(first)
        asked.add(first.entry.id)
        related |= first.entry.related
        used[first.item_type] += 1
        by_modality[first.modality] += 1
        previous = first.item_type
    # First pass keeps the quiz varied; the second lets entries that only fit an already-used type in,
    # so a small bank isn't turned away. An entry gets at most one question: no padding.
    for candidates, strict, relatives in _candidate_passes(entries, now, n, rng, period_days):
        for entry in candidates:
            if len(items) >= n:
                return items
            if entry.id in asked or (entry.id in related and not relatives):
                continue
            limit = max_per_type if strict else n
            options = [t for t in allowed
                       if used[t] < (max_write if t == "WRITE" else limit) and (single or not strict or t != previous)]
            # Spread skills first, then types; shuffle breaks ties so quizzes differ.
            rng.shuffle(options)
            options.sort(key=lambda t: (by_modality[MODALITY[t]], used[t]))
            for t in options:
                item = BUILDERS[t](entry, pool, rng)
                if item:
                    items.append(item)
                    asked.add(entry.id)
                    related |= entry.related
                    used[t] += 1
                    by_modality[item.modality] += 1
                    previous = t
                    break
    return items


def _end_on_sentence(items: list[Item], entries: list[EntryCtx], now: datetime, rng: random.Random) -> list[Item]:
    written = [i for i in items if i.item_type == "WRITE"]
    if not written:
        kept = {i.entry.id for i in items[:-1]} | {r for i in items[:-1] for r in i.entry.related}
        for entry in pick(entries, now, len(entries), rng):
            if entry.id not in kept and (item := BUILDERS["WRITE"](entry, Pool(entries), rng)):
                return [*items[:-1], item]
    return [i for i in items if i.item_type != "WRITE"] + written


def save(conn: sqlite3.Connection, user_id: int, items: list[Item], *, kind: str, focus: str,
         boss_attempt_id: int | None = None, stages: list[str | None] | None = None) -> int:
    with conn:
        assessment_id = conn.execute(
            "INSERT INTO assessments (user_id, language_code, status, kind, focus, boss_attempt_id)"
            " VALUES (?, 'es', 'GENERATED', ?, ?, ?)",
            (user_id, kind, focus, boss_attempt_id),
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
            period_days: int | None = None, with_sentence: bool = False) -> int:
    """with_sentence: end on a free sentence whenever the model is up, instead of leaving it to chance."""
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
                         period_days=period_days,
                         first=own_sentence(entries, now, rng) if kind == "WARMUP" else None)
    if with_sentence and model_ok and focus == "MIXED":
        items = _end_on_sentence(items, entries, now, rng)
    if len(items) < (MIN_WARMUP_ITEMS if kind == "WARMUP" else min(MIN_ITEMS, n)):
        if not entries:
            raise NotEnoughMaterial("Log a study session first: quizzes are built from the words you have studied.")
        raise NotEnoughMaterial(
            "Not enough material for this kind of quiz yet. Log a few more words, or try a mixed quiz."
        )
    return save(conn, user_id, items, kind=kind, focus=focus)
