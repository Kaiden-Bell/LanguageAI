"""Request/response models and input normalisation for study sessions (MVP_DESIGN.md §3, §6)."""

import re
import unicodedata
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from .assessment.feedback import Evidence, Outcome

ACTIVITY_TYPES = ("READING", "LISTENING", "WATCHING", "WRITING", "SPEAKING", "FLASHCARDS", "CLASS", "OTHER")

# Control characters other than newline/tab are rejected rather than stored.
_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def no_control_chars(value: str) -> str:
    if _BAD_CHARS.search(value):
        raise ValueError("contains unsupported control characters")
    return value


def normalize_token(text: str) -> str:
    """Canonical form used to de-duplicate concepts: NFC, case-folded, single-spaced."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _text(max_length: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]


class StudySessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_code: Literal["es"] = "es"
    mode: Literal["SELF_STUDY"]
    activity_type: Literal["READING", "LISTENING", "WATCHING", "WRITING", "SPEAKING", "FLASHCARDS", "CLASS", "OTHER"]
    duration_minutes: int = Field(ge=1, le=1440, strict=True)
    # Where they came across it. Optional: "" when they didn't say.
    context_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    # A term may carry its own meaning: "te extraño - I miss you". 200 leaves room for both halves.
    terms: list[_text(200)] = Field(min_length=1, max_length=5)
    # Multi-word terms to save as separate words only, without a phrase entry.
    words_only: list[_text(200)] = Field(default_factory=list, max_length=5)
    # The learner's own meaning for a term, by term. A term listed here is taken as Spanish as written.
    meanings: dict[_text(200), _text(200)] = Field(default_factory=dict, max_length=5)
    sentences: list[_text(300)] = Field(min_length=1, max_length=3)

    @field_validator("context_text")
    @classmethod
    def _context_clean(cls, value: str) -> str:
        return no_control_chars(value)

    @field_validator("terms", "sentences")
    @classmethod
    def _items_clean(cls, values: list[str]) -> list[str]:
        for value in values:
            no_control_chars(value)
        return values

    @model_validator(mode="after")
    def _words_only_are_terms(self):
        if not {normalize_token(w) for w in self.words_only} <= {normalize_token(t) for t in self.terms}:
            raise ValueError("words_only must list terms from this session")
        if not set(self.meanings) <= set(self.terms):
            raise ValueError("meanings must be for terms from this session")
        for meaning in self.meanings.values():
            no_control_chars(meaning)
        return self

    @field_validator("terms")
    @classmethod
    def _terms_unique(cls, values: list[str]) -> list[str]:
        if len({normalize_token(v) for v in values}) != len(values):
            raise ValueError("terms must be different from each other")
        return values


class MeaningEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term_id: int
    entry_id: int | None = None
    # "" goes back to the dictionary's.
    meaning: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class TermEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term_id: int
    text: _text(200)


class StudySessionPatch(BaseModel):
    """Corrections to a saved session. When it was, how long it took, and its XP stay as they were."""
    model_config = ConfigDict(extra="forbid")

    # In the order they were written; leaving some off the end removes them.
    sentences: list[_text(300)] | None = Field(default=None, min_length=1, max_length=3)
    context_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    # A term here may also have one new meaning in meanings.
    terms: list[TermEdit] = Field(default_factory=list, max_length=5)
    meanings: list[MeaningEdit] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _clean(self):
        for value in [*(self.sentences or []), self.context_text or "", *(m.meaning for m in self.meanings),
                      *(t.text for t in self.terms)]:
            no_control_chars(value)
        if len({t.term_id for t in self.terms}) != len(self.terms):
            raise ValueError("each term can be corrected once")
        return self


class StudySessionOut(BaseModel):
    id: int
    language_code: str
    mode: str  # GUIDED_STUDY on sessions logged before it was retired
    activity_type: str
    duration_minutes: int
    context_text: str
    terms: list[str]
    sentences: list[str]
    created_at: str
    completed_at: str | None


class StudySessionPage(BaseModel):
    total: int
    items: list[StudySessionOut]


class AwardOut(BaseModel):
    base_xp: int
    multiplier: float
    awarded_xp: int
    capped: bool


class StudySessionCreated(StudySessionOut):
    award: AwardOut


class RankOut(BaseModel):
    name: str
    min_xp: int


class StreakOut(BaseModel):
    current: int
    active_today: bool
    next_multiplier: float


class TodayOut(BaseModel):
    date: str
    study_xp: int
    study_xp_cap: int


class BossOut(BaseModel):
    # The rank whose boss is open (its XP is reached but it isn't passed yet), or None.
    rank: str | None
    status: Literal["NONE", "READY", "IN_PROGRESS", "COOLDOWN", "NEEDS_WORDS"]
    cooldown_until: str | None
    words_needed: int
    last_result: dict | None


class ProgressOut(BaseModel):
    total_xp: int
    rank: RankOut
    next_rank: RankOut | None
    # 0 while the next rank's boss is waiting: the XP is there, the battle isn't won yet.
    xp_to_next: int | None
    streak: StreakOut
    today: TodayOut
    boss: BossOut


AnalyticsPeriod = Literal["7d", "30d", "all"]


class AnalyticsSummary(BaseModel):
    xp: int
    study_minutes: int
    sessions: int
    average_minutes: float | None


class AnalyticsPoint(BaseModel):
    start: date
    xp: int = 0
    study_minutes: int = 0


class RankMilestone(RankOut):
    earned: bool
    promoted_on: date | None


class AnalyticsOut(BaseModel):
    period: AnalyticsPeriod
    summary: AnalyticsSummary
    series: list[AnalyticsPoint]
    progress: ProgressOut
    milestones: list[RankMilestone]


# ---------- assessments (MVP_DESIGN.md §8) ----------


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: int = Field(strict=True)
    text: _text(300)

    @field_validator("text")
    @classmethod
    def _text_clean(cls, value: str) -> str:
        return no_control_chars(value)


class CreateAssessmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Prefer terms logged in this rolling window, filling any gaps from the rest of the bank.
    period_days: Literal[7, 14, 30] | None = None
    # MIXED: varied questions, at most one free sentence. SENTENCES: free sentences only (the model
    # grades them). The others practise one skill.
    focus: Literal["MIXED", "SENTENCES", "READING", "LISTENING", "WRITING", "VOCABULARY", "GRAMMAR", "SPEAKING"] = "MIXED"
    # False when the browser has no Spanish voice: no listening questions then.
    listening: bool = True
    # False when the browser can't record (no microphone API, or not a secure context): no speaking
    # questions then, even with speaking turned on in Settings.
    speaking: bool = True


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[AnswerIn] = Field(min_length=1, max_length=10)


class AssessmentItemOut(BaseModel):
    id: int
    prompt: str
    concepts: list[str]
    response_text: str | None
    feedback: str | None
    evidence: list[Evidence]
    item_type: str = "WRITE"
    modality: str = "WRITING"
    skill: str = "WRITING"
    stage: str | None = None
    # What the client needs to show the question (options, tiles, a sentence with a gap, text to
    # speak). Never the answer.
    payload: dict = {}
    entry_id: int | None = None
    # Revealed once the item has been checked.
    answer: str | None = None
    outcome: Outcome | None = None
    # A missed answer in a finished quiz: {"missed", "remember"} (practice/tips.py).
    tip: dict | None = None
    # Speaking questions, once answered: transcript, per-word and per-sound scores, timing
    # (practice/speaking.py). skipped: answered with "Skip", so not scored.
    speech: dict | None = None
    skipped: bool = False


class AssessmentOut(BaseModel):
    id: int
    kind: str = "QUICK"
    focus: str = "SENTENCES"
    status: str
    created_at: str
    submitted_at: str | None
    graded_at: str | None
    # Set while a SUBMITTED attempt waits for grading: answers are saved, retry via /grade.
    grading_error: str | None
    # True while a SUBMITTED attempt waits for (or is being graded by) the background worker.
    grading: bool = False
    # True when LanguageTool could not check an answer, so grading ran without its hints.
    grammar_hints_unavailable: bool
    correct: int | None
    items: list[AssessmentItemOut]
    award: AwardOut | None
    # Once graded: what this quiz changed (assessment/progress.py). Only on single-quiz responses.
    progress: dict | None = None


class AssessmentSummary(BaseModel):
    id: int
    kind: str = "QUICK"
    status: str
    created_at: str
    graded_at: str | None
    correct: int | None
    total: int


class AssessmentPage(BaseModel):
    total: int
    items: list[AssessmentSummary]


class SystemStatus(BaseModel):
    database: str
    languagetool: str
    model: str
    speech: str = "down"
    checked_at: str
