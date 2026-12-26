"""The public API, for scripts and assistants (docs/API.md). Other people's code depends on what is here, so
fields are only ever added. Docstrings and descriptions end up in the schema an assistant reads."""

from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .. import analytics, study
from ..deps import api_user, get_db
from ..lexicon import bank
from ..schemas import AnalyticsPeriod, StudySessionCreated, StudySessionIn, StudySessionPage, no_control_chars

router = APIRouter(prefix="/api/v1", tags=["v1"])


class WordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spanish: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] = Field(
        description="A Spanish word or phrase, in any form: \"quieres\", \"te extraño\".")
    meaning: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = Field(
        "", description="What it means in English, in the form given: \"you want\". Left out, a dictionary is used.")

    @field_validator("spanish", "meaning")
    @classmethod
    def _clean(cls, value: str) -> str:
        return no_control_chars(value)


class WordsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: list[WordIn] = Field(min_length=1, max_length=50)


class AddedWord(BaseModel):
    spanish: str
    id: int
    headword: str = Field(description="The entry it was filed under: \"querer\" for \"quieres\".")
    kind: Literal["WORD", "PHRASE"]
    already_known: bool = Field(description="The entry was there before.")


class SkippedWord(BaseModel):
    spanish: str
    reason: str


class WordsAdded(BaseModel):
    added: list[AddedWord]
    skipped: list[SkippedWord]


class Word(BaseModel):
    id: int
    headword: str
    kind: Literal["WORD", "PHRASE"]
    translation: str | None
    forms_seen: list[str]
    strength: Literal["new", "weak", "learning", "strong"]


class WordPage(BaseModel):
    total: int
    items: list[Word]


class Activity(BaseModel):
    start: date = Field(description="The day, or the first of the month when the period is all.")
    xp: int
    study_minutes: int


class Analytics(BaseModel):
    period: AnalyticsPeriod
    xp: int = Field(description="XP earned in the period.")
    study_minutes: int = Field(description="Minutes logged in the period.")
    sessions: int = Field(description="Study sessions logged in the period.")
    activity: list[Activity] = Field(description="Oldest first, days without study included.")
    total_xp: int
    rank: str
    streak_days: int
    active_today: bool


class SessionIn(StudySessionIn):
    mode: Literal["SELF_STUDY"] = "SELF_STUDY"


@router.post("/words", status_code=201, response_model=WordsAdded)
def add_words(body: WordsIn, request: Request, user_id: int = Depends(api_user), conn=Depends(get_db)):
    """Add words and phrases to the word bank, without logging study. Pays no XP. Adding one that is already
    there is harmless, and never replaces a meaning the learner has set."""
    added, skipped = [], []
    with conn:
        for word in body.words:
            r = bank.add_manual(conn, request.app.state.verbs, user_id, word.spanish, meaning=word.meaning or None)
            if "skipped" in r:
                skipped.append(SkippedWord(spanish=word.spanish, reason=r["skipped"]))
            else:
                added.append(AddedWord(spanish=word.spanish, id=r["entry_id"], headword=r["headword"], kind=r["kind"],
                                       already_known=r["merged"]))
    if added:
        request.app.state.enricher.kick()
    return WordsAdded(added=added, skipped=skipped)


@router.get("/words", response_model=WordPage)
def find_words(
    request: Request,
    q: str = Query("", max_length=100, description="Spanish or English, accents optional. Any form of a verb finds it."),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user_id: int = Depends(api_user),
    conn=Depends(get_db),
):
    """Search the word bank, newest first."""
    total, items = bank.list_entries(conn, user_id, q, None, "recent", limit, offset, verbs=request.app.state.verbs)
    return WordPage(total=total, items=[Word(**{k: i[k] for k in Word.model_fields}) for i in items])


@router.post("/study-sessions", status_code=201, response_model=StudySessionCreated)
def log_session(body: SessionIn, request: Request, user_id: int = Depends(api_user), conn=Depends(get_db)):
    """Log study that really happened. It pays XP, counts for the streak and adds its terms to the word bank.
    Needs 1 to 5 terms and 1 to 3 Spanish sentences that use them; the sentences come back as quiz questions.
    Give each term's English in `meanings`, keyed by the term. Every call logs a new session, so after an
    unclear failure look at the newest sessions before trying again."""
    created = study.create(conn, request.app.state.verbs, user_id, body, datetime.now(timezone.utc),
                           request.app.state.settings.tz)
    request.app.state.enricher.kick()
    return created


@router.get("/study-sessions", response_model=StudySessionPage)
def recent_sessions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user_id: int = Depends(api_user),
    conn=Depends(get_db),
):
    """Logged study sessions, newest first."""
    return study.newest(conn, user_id, limit, offset)


@router.get("/analytics", response_model=Analytics)
def study_analytics(request: Request, period: AnalyticsPeriod = "30d", user_id: int = Depends(api_user),
                    conn=Depends(get_db)):
    """XP, study time and sessions over a period, with the current rank and streak."""
    # One snapshot, in case background grading finishes mid-request.
    with conn:
        conn.execute("BEGIN")
        r = analytics.report(conn, user_id, period, datetime.now(timezone.utc), request.app.state.settings.tz)
    return Analytics(period=r.period, xp=r.summary.xp, study_minutes=r.summary.study_minutes, sessions=r.summary.sessions,
                     activity=[Activity(**p.model_dump()) for p in r.series], total_xp=r.progress.total_xp,
                     rank=r.progress.rank.name, streak_days=r.progress.streak.current,
                     active_today=r.progress.streak.active_today)


@router.get("/openapi.json", include_in_schema=False)
def schema():
    """Open to anyone who can reach the app: it describes the API and holds no data."""
    return get_openapi(title="SpanishRanked API", version="1", routes=router.routes,
                       description="Add words to a Spanish learner's word bank and log their study sessions.")
