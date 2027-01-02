"""The public demo (LANGUAGEAI_DEMO=1): anyone can try the app, without an account.

* Every visitor gets their own database file, copied from a template. Nobody can reach another
  visitor's data, and the rest of the app keeps working as if it had one owner.
* The visitor's cookie is an ordinary sign-in cookie. Its hash names the file.
* Visits live in memory and on disk for a few hours, and end when the server restarts. Run one process.
* Claude is behind four limits, from the outside in: a bot check to start a visit (Turnstile), graded quizzes
  a day per browser and per network address (DailyQuizzes), calls per quiz, and money (SpendingLimit).
* Only the routes in ROUTES exist. A new route stays out of the demo until it is listed here.
* The template is its own file of made-up study (demo_sample.py), rebuilt every day so that its dates stay
  recent. Turning the demo on over a real install never shows its data.
"""

import asyncio
import contextlib
import hashlib
import ipaddress
import logging
import os
import secrets
import shutil
import sqlite3
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import anyio.to_thread
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import db, demo_sample, demo_stats
from .clients.claude import BudgetSpent, ClaudeClient
from .clients.model import LanguageModel, ModelUnavailable
from .clients.turnstile import MAX_TOKEN, Turnstile, TurnstileUnavailable
from .config import Settings
from .deps import SESSION_COOKIE
from .lexicon.verbs import VerbData
from .security import hash_token, new_token

log = logging.getLogger(__name__)

VISIT_HOURS = 2
MAX_VISITS = 200
STARTS_PER_HOUR = 5  # per network address
REQUESTS_PER_MINUTE = 600  # per network address, which a whole office may share
QUIZZES_PER_DEVICE = 5  # graded by Claude, per UTC day
QUIZZES_PER_ADDRESS = 20  # the same, for everyone behind one network address
CALLS_PER_QUIZ = 6  # three sentences at most, each with one retry
DEVICE_COOKIE = "languageai_demo_device"
DEVICE_HOURS = 48  # outlasts the day of any visit it started
MAX_BODY_BYTES = 64 * 1024
MAX_PAGES = 1500  # 6 MB per visit at SQLite's 4 KB pages
SWEEP_SECONDS = 60
THREADS = 100  # the default 40 could all be waiting for Claude
TOO_LONG = "That's too much text for the demo."

ROUTES = {
    ("GET", "/api/auth/me"),
    ("POST", "/api/study-sessions"),
    ("GET", "/api/study-sessions/{session_id}"),
    ("PATCH", "/api/study-sessions/{session_id}"),
    ("DELETE", "/api/study-sessions/{session_id}"),
    ("GET", "/api/progress"),
    ("GET", "/api/progress/skills"),
    ("GET", "/api/progress/analytics"),
    ("POST", "/api/assessments"),
    ("GET", "/api/assessments"),
    ("GET", "/api/assessments/activity"),
    ("GET", "/api/assessments/{assessment_id}"),
    ("POST", "/api/assessments/{assessment_id}/submit"),
    ("POST", "/api/assessments/{assessment_id}/answers"),
    ("POST", "/api/assessments/{assessment_id}/grade"),
    ("GET", "/api/system/status"),
    ("POST", "/api/bank"),
    ("GET", "/api/bank"),
    ("GET", "/api/bank/{entry_id}"),
    ("PATCH", "/api/bank/{entry_id}"),
    ("DELETE", "/api/bank/{entry_id}"),
    ("GET", "/api/notebook"),
    ("GET", "/api/lookup"),
    ("POST", "/api/warmups"),
    ("POST", "/api/today"),
    ("GET", "/api/boss"),
    ("GET", "/api/settings"),
    ("PATCH", "/api/settings"),
    ("GET", "/api/settings/themes"),
}

# Lookups are off in the demo, so a new word must not wait for one.
_VISIT_SQL = """
CREATE TABLE demo_visit (device TEXT NOT NULL, day TEXT NOT NULL, last_sample_quiz INTEGER NOT NULL);
CREATE TABLE demo_graded (quiz INTEGER PRIMARY KEY, calls INTEGER NOT NULL);
UPDATE users SET must_change_password = 0;
CREATE TRIGGER demo_new_lexeme AFTER INSERT ON lexemes WHEN NEW.enrich_status = 'pending'
    BEGIN UPDATE lexemes SET enrich_status = 'offline' WHERE id = NEW.id; END;
CREATE TRIGGER demo_new_entry AFTER INSERT ON bank_entries WHEN NEW.translation_status = 'pending'
    BEGIN UPDATE bank_entries SET translation_status = 'offline' WHERE id = NEW.id; END;
"""


def only_listed(router: APIRouter) -> APIRouter:
    """The router without the routes the demo leaves out."""
    kept = [r for r in router.routes if all((m, r.path) in ROUTES for m in r.methods)]
    return APIRouter(routes=kept)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------- spending ----------


class SpendingLimit:
    """What the demo has spent on Claude, in millionths of a dollar per UTC day.

    It has its own small database, so that it can sit on a disk that outlives the server.
    """

    def __init__(self, path: Path, daily_usd: float, monthly_usd: float, *, now: Callable[[], datetime] = _utcnow):
        self._path, self._now = path, now
        self._daily, self._monthly = int(daily_usd * 1_000_000), int(monthly_usd * 1_000_000)
        with closing(db.connect(path)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS spending (day TEXT PRIMARY KEY, amount INTEGER NOT NULL)")

    def _spent(self, conn: sqlite3.Connection, day: str) -> tuple[int, int]:
        return tuple(conn.execute(
            "SELECT COALESCE(SUM(amount) FILTER (WHERE day = ?), 0), COALESCE(SUM(amount), 0) FROM spending"
            " WHERE day LIKE ? || '%'", (day, day[:7])).fetchone())

    def _fits(self, conn: sqlite3.Connection, day: str, amount: int) -> bool:
        today, month = self._spent(conn, day)
        return today + amount <= self._daily and month + amount <= self._monthly

    def reserve(self, amount: int) -> tuple[str, int]:
        day = self._now().date().isoformat()
        with closing(db.connect(self._path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")  # so two calls can't both take the last of the budget
            if not self._fits(conn, day, amount):
                raise BudgetSpent("The demo's AI budget is used up for now. Everything else still works.")
            conn.execute("INSERT INTO spending VALUES (?, ?) ON CONFLICT (day) DO UPDATE"
                         " SET amount = amount + excluded.amount", (day, amount))
        return day, amount

    def settle(self, ticket: tuple[str, int], actual: int) -> None:
        day, reserved = ticket
        with closing(db.connect(self._path)) as conn, conn:
            conn.execute("UPDATE spending SET amount = amount + ? WHERE day = ?", (actual - reserved, day))

    def has_room(self) -> bool:
        with closing(db.connect(self._path)) as conn:
            return self._fits(conn, self._now().date().isoformat(), 5_000)  # more than any one call reserves


class DailyQuizzes:
    """How many quizzes Claude has graded today (UTC) for each browser and each network address.

    Kept next to the spending, so that a restart doesn't hand out a new day's worth. Both are stored hashed
    with a key that is deleted, along with the counts, when the day is over.
    """

    def __init__(self, path: Path, *, now: Callable[[], datetime] = _utcnow):
        self._path, self._now = path, now
        with closing(db.connect(path)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS quiz_days (day TEXT PRIMARY KEY, salt BLOB NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS graded_quizzes (who TEXT PRIMARY KEY, used INTEGER NOT NULL)")
        demo_stats.create(path)

    def _refusal(self, conn: sqlite3.Connection, device: str, address: str) -> tuple[str | None, list[str]]:
        """Why there is no quiz left, if so, and the keys to count one under."""
        day = self._now().date().isoformat()
        row = conn.execute("SELECT salt FROM quiz_days WHERE day = ?", (day,)).fetchone()
        if row is None:
            conn.execute("DELETE FROM quiz_days")
            conn.execute("DELETE FROM graded_quizzes")
            row = conn.execute("INSERT INTO quiz_days VALUES (?, ?) RETURNING salt",
                               (day, secrets.token_bytes(16))).fetchone()
        keys, refusal = [], None
        for who, limit, message in (
            (f"device {device}", QUIZZES_PER_DEVICE, f"You've used today's {QUIZZES_PER_DEVICE} AI-graded quizzes."),
            (f"address {address}", QUIZZES_PER_ADDRESS, "Your network has used today's AI-graded quizzes."),
        ):
            key = hashlib.sha256(row["salt"] + who.encode()).hexdigest()
            used = conn.execute("SELECT used FROM graded_quizzes WHERE who = ?", (key,)).fetchone()
            if used and used[0] >= limit:
                refusal = refusal or f"{message} Everything else still works."
            keys.append(key)
        return refusal, keys

    def take(self, device: str, address: str) -> None:
        with closing(db.connect(self._path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")  # so two quizzes can't both be the last one
            refusal, keys = self._refusal(conn, device, address)
            if refusal:
                raise ModelUnavailable(refusal)
            conn.executemany("INSERT INTO graded_quizzes VALUES (?, 1) ON CONFLICT (who) DO UPDATE SET used = used + 1",
                             [(k,) for k in keys])
            used = conn.execute("SELECT used FROM graded_quizzes WHERE who = ?", (keys[0],)).fetchone()[0]
            demo_stats.add(conn, self._now().date().isoformat(), ai_quizzes=1,
                           devices_at_limit=int(used == QUIZZES_PER_DEVICE))

    def any_left(self, device: str, address: str) -> bool:
        with closing(db.connect(self._path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            return self._refusal(conn, device, address)[0] is None


class VisitModel:
    """The shared model, for one visitor and, when there is something to grade, one quiz."""

    def __init__(self, model: LanguageModel, path: Path, quizzes: DailyQuizzes, address: str, quiz: int | None):
        self._model, self._path, self._quizzes = model, path, quizzes
        self._address, self._quiz = address, quiz

    @staticmethod
    def _device(conn: sqlite3.Connection) -> str:
        return conn.execute("SELECT device FROM demo_visit").fetchone()[0]

    def chat_json(self, system: str, user: str, schema: dict, *, max_tokens: int = 512) -> str:
        with closing(db.connect(self._path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT calls FROM demo_graded WHERE quiz = ?", (self._quiz,)).fetchone()
            if row is None:  # the quiz counts once, however many sentences and retries it takes
                self._quizzes.take(self._device(conn), self._address)
                conn.execute("INSERT INTO demo_graded VALUES (?, 1)", (self._quiz,))
            elif row["calls"] < CALLS_PER_QUIZ:
                conn.execute("UPDATE demo_graded SET calls = calls + 1 WHERE quiz = ?", (self._quiz,))
            else:
                raise ModelUnavailable("This quiz has been sent for grading too many times.")
        return self._model.chat_json(system, user, schema, max_tokens=max_tokens)

    def status(self) -> str:
        with closing(db.connect(self._path)) as conn:
            device = self._device(conn)
        return self._model.status() if self._quizzes.any_left(device, self._address) else "down"


# ---------- visits ----------


class RateLimit:
    """At most ``limit`` events per ``seconds`` for each key."""

    def __init__(self, limit: int, seconds: float, *, clock: Callable[[], float] = time.monotonic):
        self._limit, self._seconds, self._clock = limit, seconds, clock
        self._events: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self._lock:
            now, events = self._clock(), self._events[key]
            while events and events[0] <= now - self._seconds:
                events.popleft()
            if len(events) >= self._limit:
                return False
            events.append(now)
            return True

    def forget_old(self) -> None:
        with self._lock:
            now = self._clock()
            for key in [k for k, events in self._events.items() if not events or events[-1] <= now - self._seconds]:
                del self._events[key]


class Visits:
    def __init__(self, settings: Settings, *, now: Callable[[], datetime] = _utcnow):
        self._template, self._dir, self._now = settings.db_path, settings.data_dir / "visits", now
        self._header, self._tz = settings.demo_address_header, settings.tz
        self._built_on = None
        self._ends: dict[str, datetime] = {}  # hash of the cookie -> when the visit ends
        self._lock = threading.Lock()
        self._salt = secrets.token_bytes(16)
        self.starts = RateLimit(STARTS_PER_HOUR, 3600)
        self.requests = RateLimit(REQUESTS_PER_MINUTE, 60)
        self._stats = spending_path(settings)
        self.quizzes = DailyQuizzes(self._stats, now=lambda: self._now())

    def clear(self) -> None:
        for path in self._dir.glob("*.db"):  # cut short by a restart, or left by a crash
            self._count(path)
        shutil.rmtree(self._dir, ignore_errors=True)
        self._dir.mkdir(parents=True)

    def build_template(self, verbs: VerbData) -> None:
        """Make the sample data, unless today's is already there."""
        now = self._now()
        today = now.astimezone(self._tz).date()
        if self._built_on == today:
            return
        fresh = self._template.with_suffix(".new")
        fresh.unlink(missing_ok=True)
        demo_sample.build(fresh, verbs, now, self._tz)
        os.replace(fresh, self._template)  # a visit being copied right now keeps reading the old one
        self._built_on = today

    def _address(self, request: Request) -> str:
        raw = request.headers.get(self._header, "") if self._header else ""
        raw = raw or (request.client.host if request.client else "")
        with contextlib.suppress(ValueError):
            address = ipaddress.ip_address(raw)
            address = getattr(address, "ipv4_mapped", None) or address
            raw = str(address)
            if address.version == 6:  # one home or phone usually has a whole /64 to pick from
                raw = str(ipaddress.ip_network(f"{address}/64", strict=False))
        return raw

    def address_key(self, request: Request) -> str:
        """The visitor's network address, hashed with a key that is lost at every restart."""
        return hashlib.sha256(self._salt + self._address(request).encode()).hexdigest()

    def find(self, request: Request) -> Path | None:
        """The database of the visit this request belongs to."""
        name = hash_token(request.cookies.get(SESSION_COOKIE, ""))
        ends = self._ends.get(name)
        return self._dir / f"{name}.db" if ends and ends > self._now() else None

    def connect(self, request: Request) -> sqlite3.Connection:
        path = self.find(request)
        if path is None:
            raise HTTPException(401, "Your demo visit has ended.")
        try:
            # mode=rw: a visit deleted a moment ago must not come back as an empty file.
            conn = db.connect(f"file:{path}?mode=rw", check_same_thread=False, uri=True)
        except sqlite3.OperationalError:
            raise HTTPException(401, "Your demo visit has ended.")
        conn.execute(f"PRAGMA max_page_count = {MAX_PAGES}")
        return conn

    def model(self, request: Request, shared: LanguageModel) -> VisitModel:
        path = self.find(request)
        if path is None:
            raise HTTPException(401, "Your demo visit has ended.")
        quiz = request.path_params.get("assessment_id")
        return VisitModel(shared, path, self.quizzes, self._address(request), int(quiz) if quiz else None)

    def start(self, address: str, device: str) -> str:
        """A new visit. Returns its cookie."""
        self.sweep()
        token, now = new_token(), self._now()
        name, ends = hash_token(token), now + timedelta(hours=VISIT_HOURS)
        with self._lock:
            if len(self._ends) >= MAX_VISITS:
                raise HTTPException(503, "The demo is full right now. Please try again in a little while.")
            if not self.starts.allow(address):
                raise HTTPException(429, "You've started several demos in the last hour. Please try again later.")
            self._ends[name] = ends
        path = self._dir / f"{name}.db"
        try:
            shutil.copyfile(self._template, path)
            with closing(db.connect(path)) as conn:
                conn.executescript(_VISIT_SQL)
                with conn:
                    conn.execute("INSERT INTO demo_visit SELECT ?, ?, COALESCE(MAX(id), 0) FROM assessments",
                                 (hash_token(device), now.date().isoformat()))
                    conn.execute(
                        "INSERT INTO auth_sessions (user_id, token_hash, csrf_token, expires_at)"
                        " SELECT id, ?, ?, ? FROM users", (name, new_token(), db.utc_timestamp(ends)))
        except (OSError, sqlite3.Error):
            log.exception("could not start a demo visit")
            with self._lock:
                self._ends.pop(name, None)
            self._delete(name)
            raise HTTPException(503, "The demo couldn't start. Please try again in a little while.")
        return token

    def _count(self, path: Path) -> None:
        try:
            demo_stats.count_visit(self._stats, path)
        except (sqlite3.Error, TypeError):  # TypeError: it never finished starting
            log.warning("a demo visit could not be counted", exc_info=True)

    def _delete(self, name: str) -> None:
        for suffix in (".db", ".db-journal"):
            (self._dir / f"{name}{suffix}").unlink(missing_ok=True)

    def sweep(self) -> None:
        """Delete the visits that have ended."""
        with self._lock:
            ended = [name for name, ends in self._ends.items() if ends <= self._now()]
            for name in ended:
                del self._ends[name]
        for name in ended:
            self._count(self._dir / f"{name}.db")
            self._delete(name)
        self.starts.forget_old()
        self.requests.forget_old()


# ---------- the app ----------

router = APIRouter(prefix="/api/demo", tags=["demo"])


class StartIn(BaseModel):
    turnstile_token: str = Field("", max_length=MAX_TOKEN)


@router.get("")
def about(request: Request):
    """What the start page needs before there is a visit. An empty key means there is no bot check."""
    settings = request.app.state.settings
    return {"turnstile_site_key": settings.demo_turnstile_site_key, "waitlist_url": settings.demo_waitlist_url}


@router.post("/start", status_code=204)
def start_visit(request: Request, response: Response, body: StartIn | None = None):
    """Begin a visit, or carry on with the one this browser already has."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(403, "Start the demo from its own page.")
    visits: Visits = request.app.state.visits
    if visits.find(request):
        return
    if turnstile := request.app.state.turnstile:
        try:
            if not turnstile.passed(body.turnstile_token if body else ""):
                raise HTTPException(403, "The check that you're not a bot didn't pass. Please try again.")
        except TurnstileUnavailable:
            raise HTTPException(503, "The check that you're not a bot isn't working right now. Please try again later.")
    # Clearing this cookie makes a new device, which is why addresses have a limit too.
    device = request.cookies.get(DEVICE_COOKIE) or new_token()
    visit = visits.start(visits.address_key(request), device)
    for name, value, hours in ((SESSION_COOKIE, visit, VISIT_HOURS), (DEVICE_COOKIE, device, DEVICE_HOURS)):
        response.set_cookie(name, value, max_age=hours * 3600, httponly=True, samesite="lax",
                            secure=request.app.state.settings.secure_cookies, path="/")


class Guard:
    """Stops oversized and too frequent requests before the app reads them, and adds security headers."""

    HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
               (b"referrer-policy", b"strict-origin-when-cross-origin")]

    def __init__(self, app, visits: Visits):
        self._app, self._visits = app, visits

    def _refusal(self, request: Request) -> JSONResponse | None:
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": TOO_LONG}, 413)
        if request.url.path.startswith("/api/") and request.url.path != "/api/health" \
                and not self._visits.requests.allow(self._visits.address_key(request)):
            return JSONResponse({"detail": "Too many requests. Please wait a minute."}, 429)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self._app(scope, receive, send)

        received = 0

        async def limited_receive():
            # A body sent in chunks doesn't say how long it is, so it is counted on the way in.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(413, TOO_LONG)
            return message

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *self.HEADERS]}
            await send(message)

        await (self._refusal(Request(scope)) or self._app)(scope, limited_receive, send_with_headers)


def _database_error(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    if exc.sqlite_errorcode == sqlite3.SQLITE_FULL:
        return JSONResponse({"detail": "This demo visit can't hold any more."}, 409)
    log.error("database error in the demo", exc_info=exc)
    return JSONResponse({"detail": "Something went wrong."}, 500)


def spending_path(settings: Settings) -> Path:
    settings.demo_counts_path.parent.mkdir(parents=True, exist_ok=True)
    return settings.demo_counts_path


def claude(settings: Settings) -> ClaudeClient:
    return ClaudeClient(settings.anthropic_api_key,
                        SpendingLimit(spending_path(settings), settings.demo_daily_usd, settings.demo_monthly_usd))


def install(app: FastAPI, settings: Settings) -> None:
    if bool(settings.demo_turnstile_site_key) != bool(settings.demo_turnstile_secret):
        raise ValueError("Set both LANGUAGEAI_DEMO_TURNSTILE_SITE_KEY and LANGUAGEAI_DEMO_TURNSTILE_SECRET, or neither.")
    if settings.demo_waitlist_url and not settings.demo_waitlist_url.startswith("https://"):
        raise ValueError("LANGUAGEAI_DEMO_WAITLIST_URL must start with https://")
    if not settings.demo_turnstile_secret:
        log.warning("The demo has no bot check: set the LANGUAGEAI_DEMO_TURNSTILE_ variables before it goes public.")
    if not settings.demo_address_header:
        log.warning("LANGUAGEAI_DEMO_ADDRESS_HEADER is not set: behind a proxy, all visitors would share one"
                    " address and its limits.")
    app.state.turnstile = Turnstile(settings.demo_turnstile_secret) if settings.demo_turnstile_secret else None
    app.state.visits = Visits(settings)
    app.include_router(router)
    app.add_exception_handler(sqlite3.OperationalError, _database_error)
    app.add_middleware(Guard, visits=app.state.visits)


@contextlib.asynccontextmanager
async def running(visits: Visits, verbs: VerbData):
    """Deletes visits as they end and keeps the template recent, for as long as the app runs."""
    # The access log would record addresses, and searches as part of the URL.
    logging.getLogger("uvicorn.access").disabled = True
    visits.clear()
    anyio.to_thread.current_default_thread_limiter().total_tokens = THREADS

    async def sweep_forever():
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            try:
                await asyncio.to_thread(visits.sweep)
                await asyncio.to_thread(visits.build_template, verbs)
            except Exception:
                log.exception("looking after the demo visits failed")

    task = asyncio.create_task(sweep_forever())
    try:
        yield
    finally:
        task.cancel()
        visits.clear()
