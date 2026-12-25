"""Skill profile from real answers only (docs/ROADMAP.md Phase 4).

Each skill is scored from its own evidence: Reading from reading questions, Listening from listening
questions, Writing from typed and free-sentence answers, Speaking from recorded answers (read aloud).
A recency-weighted mean of the last answers (HIT 1, PARTIAL 0.5, MISS 0). Below MIN_ANSWERS a skill
is "Not yet assessed". No CEFR level is claimed.
"""

import json
import sqlite3
from collections import defaultdict

from ..lexicon.grammar_terms import TENSES

WINDOW = 30
MIN_ANSWERS = 8
DECAY = 0.95
VALUE = {"HIT": 1.0, "PARTIAL": 0.5, "MISS": 0.0}

SKILLS = [("READING", "Reading"), ("LISTENING", "Listening"), ("WRITING", "Writing"), ("SPEAKING", "Speaking")]
AREAS = [("VOCABULARY", "Vocabulary"), ("GRAMMAR", "Grammar")]


def _weighted_score(outcomes: list[str]) -> float | None:
    """outcomes newest first."""
    if not outcomes:
        return None
    weights = [DECAY**i for i in range(len(outcomes))]
    return sum(w * VALUE[o] for w, o in zip(weights, outcomes)) / sum(weights)


def area_of(skill: str) -> str | None:
    if skill == "GRAMMAR":
        return "GRAMMAR"
    return "VOCABULARY" if skill in ("VOCABULARY", "COMPREHENSION") else None


def _summary(key: str, label: str, outcomes: list[str]) -> dict:
    recent, before = outcomes[:WINDOW], outcomes[WINDOW:WINDOW * 2]
    assessed = len(recent) >= MIN_ANSWERS
    score = _weighted_score(recent) if assessed else None
    trend = None
    if assessed and len(before) >= MIN_ANSWERS:
        trend = round(score - _weighted_score(before), 3)
    return {"key": key, "label": label, "status": "ASSESSED" if assessed else "NOT_ASSESSED",
            "score": round(score, 3) if score is not None else None, "answers": len(outcomes),
            "answers_needed": max(0, MIN_ANSWERS - len(outcomes)), "trend": trend}


def profile(conn: sqlite3.Connection, user_id: int, *, before_evidence_id: int | None = None) -> dict:
    """before_evidence_id: only answers recorded before that evidence row (the profile as it was then)."""
    rows = conn.execute(
        "SELECT ce.outcome, ce.modality, i.skill, i.item_type, i.answer_json, c.token"
        " FROM concept_evidence ce JOIN assessment_items i ON i.id = ce.assessment_item_id"
        " JOIN assessments a ON a.id = i.assessment_id JOIN concepts c ON c.id = ce.concept_id"
        " WHERE a.user_id = ? AND ce.evidence_type = 'ASSESSMENT' AND ce.id < ? ORDER BY ce.id DESC",
        (user_id, before_evidence_id if before_evidence_id is not None else 2**62),
    ).fetchall()
    by_modality, by_area = defaultdict(list), defaultdict(list)
    tenses, words = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in rows:
        by_modality[r["modality"]].append(r["outcome"])
        area = area_of(r["skill"])
        if area:
            by_area[area].append(r["outcome"])
        key = json.loads(r["answer_json"]) if r["answer_json"] else {}
        if area == "GRAMMAR" and key.get("tense") in TENSES:
            t = tenses[key["tense"]]
            t[0] += r["outcome"] == "HIT"
            t[1] += 1
        if area == "VOCABULARY":
            w = words[r["token"]]
            w[0] += r["outcome"] == "HIT"
            w[1] += 1

    def weakest(table, label):
        ranked = sorted(((v[0] / v[1], -v[1], k) for k, v in table.items() if v[1] >= 2 and v[0] < v[1]))
        return [{"label": label(k), "correct": table[k][0], "total": table[k][1]} for _, _, k in ranked[:3]]

    areas = []
    for key, label in AREAS:
        s = _summary(key, label, by_area[key])
        s["weakest"] = weakest(tenses, lambda k: TENSES[k]["label"]) if key == "GRAMMAR" else weakest(words, str)
        areas.append(s)
    return {"skills": [_summary(k, label, by_modality[k]) for k, label in SKILLS], "areas": areas,
            "min_answers": MIN_ANSWERS}


TRAIL = 12  # answers before a quiz that its recap draws, so its own have something to be compared with


def replay(conn: sqlite3.Connection, user_id: int, first_evidence_id: int, last_evidence_id: int) -> dict[str, dict]:
    """How each score moved through one quiz's answers, by skill or area key.

    trail: the score after each of the last answers before it. steps: after each answer in it.
    """
    answers = defaultdict(list)
    for r in conn.execute(
        "SELECT ce.id, ce.outcome, ce.modality, i.skill, i.id AS item_id"
        " FROM concept_evidence ce JOIN assessment_items i ON i.id = ce.assessment_item_id"
        " JOIN assessments a ON a.id = i.assessment_id"
        " WHERE a.user_id = ? AND ce.evidence_type = 'ASSESSMENT' AND ce.id <= ? ORDER BY ce.id",
        (user_id, last_evidence_id),
    ):
        for key in filter(None, (r["modality"], area_of(r["skill"]))):
            answers[key].append(r)

    out = {}
    for key, rows in answers.items():
        start = next((i for i, r in enumerate(rows) if r["id"] >= first_evidence_id), len(rows))
        scores = {n: _summary(key, "", [r["outcome"] for r in reversed(rows[:n])])["score"]
                  for n in range(max(1, start - TRAIL + 1), len(rows) + 1)}
        out[key] = {
            "trail": [s for n, s in scores.items() if n <= start and s is not None],
            "steps": [{"item_id": r["item_id"], "outcome": r["outcome"], "score": scores[n]}
                      for n, r in enumerate(rows[start:], start + 1)],
        }
    return out
