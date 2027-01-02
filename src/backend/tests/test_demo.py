"""The public demo: private visits, limits, spending and the Claude client."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx
import httpx2
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app import db, demo, manage
from app.assessment.feedback import reply_schema
from app.clients.claude import BudgetSpent, ClaudeClient, cost
from app.clients.model import ModelUnavailable
from app.clients.turnstile import Turnstile
from app.main import create_app
from app.owner import bootstrap_owner

ENTRY = {"mode": "SELF_STUDY", "activity_type": "WRITING", "duration_minutes": 20,
         "terms": ["hablar - to speak", "casa - house"], "sentences": ["Yo hablo en mi casa."]}


class FakeModel:
    calls = 0

    def chat_json(self, system, user, schema, *, max_tokens=512):
        self.calls += 1
        tokens = schema["properties"]["evidence"]["items"]["properties"]["concept_token"]["enum"]
        return json.dumps({"feedback": "Good.", "evidence": [
            {"concept_token": t, "outcome": "HIT", "issue": "none"} for t in tokens]})

    def status(self):
        return "ok"


class Clock:
    def __init__(self):
        self.time = datetime.now(timezone.utc)

    def __call__(self):
        return self.time


@pytest.fixture(autouse=True)
def empty_template(monkeypatch):
    """These tests start from nothing. The sample learner has its own (test_demo_sample.py)."""
    built = []

    def build(path, verbs, now, tz):
        with demo.closing(db.connect(path)) as conn:
            db.migrate(conn)
            bootstrap_owner(conn)
        built.append(now)

    monkeypatch.setattr(demo.demo_sample, "build", build)
    return built


@pytest.fixture
def demo_settings(settings):
    return replace(settings, demo=True, demo_address_header="X-Address")


@pytest.fixture
def app(demo_settings):
    app = create_app(demo_settings, model=FakeModel())
    app.state.visits._now = Clock()
    with TestClient(app):
        yield app


def browser(app, address="203.0.113.1"):
    return TestClient(app, headers={"X-Address": address})


def visit(app, address="203.0.113.1"):
    b = browser(app, address)
    assert b.post("/api/demo/start").status_code == 204
    me = b.get("/api/auth/me").json()
    assert not me["must_change_password"]
    b.headers["X-CSRF-Token"] = me["csrf_token"]
    return b


def files(app):
    return sorted(p.name for p in app.state.visits._dir.iterdir())


# ---------- visits ----------


def test_visitors_never_see_each_other(app):
    a, b = visit(app), visit(app)
    saved = a.post("/api/study-sessions", json=ENTRY)
    assert saved.status_code == 201, saved.text
    assert a.get("/api/bank").json()["total"] == 2
    assert b.get("/api/bank").json()["total"] == 0
    assert b.get(f"/api/study-sessions/{saved.json()['id']}").status_code == 404
    assert visit(app).get("/api/bank").json()["total"] == 0  # and the template is untouched


@pytest.mark.parametrize("cookie", [None, "", "made-up", "../demo-template", "x" * 5000])
def test_a_made_up_cookie_gets_nothing(app, cookie):
    b = browser(app)
    if cookie is not None:
        b.cookies.set("languageai_session", cookie)
    for path in ("/api/auth/me", "/api/bank", "/api/system/status"):
        assert b.get(path).status_code == 401
    assert files(app) == []


def test_changes_need_the_csrf_token(app):
    b = visit(app)
    del b.headers["X-CSRF-Token"]
    assert b.post("/api/study-sessions", json=ENTRY).status_code == 403


def test_starting_again_carries_on_with_the_same_visit(app):
    b = visit(app)
    b.post("/api/study-sessions", json=ENTRY)
    assert b.post("/api/demo/start").status_code == 204
    assert b.get("/api/bank").json()["total"] == 2
    assert len(files(app)) == 1


def test_a_visit_ends_and_is_deleted(app):
    b = visit(app)
    clock = app.state.visits._now
    clock.time += timedelta(hours=demo.VISIT_HOURS, seconds=-5)
    app.state.visits.sweep()
    assert b.get("/api/bank").status_code == 200
    clock.time += timedelta(seconds=6)
    assert b.get("/api/bank").status_code == 401
    app.state.visits.sweep()
    assert files(app) == []
    assert b.get("/api/bank").status_code == 401 and files(app) == []


def test_a_file_deleted_mid_visit_does_not_come_back_empty(app):
    b = visit(app)
    for path in app.state.visits._dir.iterdir():
        path.unlink()
    assert b.get("/api/bank").status_code == 401
    assert files(app) == []


def test_a_restart_deletes_every_visit(demo_settings):
    with TestClient(create_app(demo_settings, model=FakeModel())) as c:
        assert c.post("/api/demo/start").status_code == 204
        cookies = dict(c.cookies)
    with TestClient(app := create_app(demo_settings, model=FakeModel()), cookies=cookies) as c:
        assert files(app) == []
        assert c.get("/api/auth/me").status_code == 401


def test_a_real_database_is_never_used(settings, demo_settings):
    with TestClient(create_app(settings)):
        real = settings.db_path.read_bytes()
    with TestClient(app := create_app(demo_settings, model=FakeModel())):
        visit(app).post("/api/study-sessions", json=ENTRY)
    assert demo_settings.db_path != settings.db_path
    assert settings.db_path.read_bytes() == real


def test_the_sample_is_rebuilt_once_a_day(app, empty_template):
    visits, verbs = app.state.visits, app.state.verbs
    empty_template.clear()
    visits._now.time = datetime(2030, 5, 1, 10, tzinfo=timezone.utc)
    for _ in range(2):
        visits.build_template(verbs)
    visits._now.time += timedelta(days=1)
    visits.build_template(verbs)
    assert [t.day for t in empty_template] == [1, 2]
    visit(app)


def test_words_never_wait_for_a_lookup(app):
    b = visit(app)
    b.post("/api/study-sessions", json=ENTRY)
    b.post("/api/bank", json={"terms": ["te extraño"]})
    items = b.get("/api/bank").json()["items"]
    assert {i["kind"] for i in items} == {"WORD", "PHRASE"} and {i["lookup_status"] for i in items} == {"offline"}


# ---------- limits ----------


def test_starts_are_limited_per_address(app):
    for _ in range(demo.STARTS_PER_HOUR):
        assert browser(app).post("/api/demo/start").status_code == 204
    assert browser(app).post("/api/demo/start").status_code == 429
    assert browser(app, "203.0.113.2").post("/api/demo/start").status_code == 204


def test_one_ipv6_network_counts_as_one_address(app):
    for i in range(demo.STARTS_PER_HOUR):
        assert browser(app, f"2001:db8:1:2::{i + 1}").post("/api/demo/start").status_code == 204
    assert browser(app, "2001:db8:1:2:ffff::1").post("/api/demo/start").status_code == 429
    assert browser(app, "2001:db8:1:3::1").post("/api/demo/start").status_code == 204


def test_a_full_demo_says_so_and_frees_up(app, monkeypatch):
    monkeypatch.setattr(demo, "MAX_VISITS", 2)
    visit(app), visit(app)
    full = browser(app).post("/api/demo/start")
    assert full.status_code == 503 and "full" in full.json()["detail"]
    app.state.visits._now.time += timedelta(hours=demo.VISIT_HOURS)
    assert browser(app).post("/api/demo/start").status_code == 204


def test_a_full_disk_says_so_and_leaves_nothing_behind(app, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as m:
        m.setattr(demo.shutil, "copyfile", full)
        assert browser(app).post("/api/demo/start").status_code == 503
    assert files(app) == [] and app.state.visits._ends == {}


def test_another_site_cannot_start_a_visit(app):
    b = browser(app)
    assert b.post("/api/demo/start", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_oversized_bodies_are_refused(app):
    b = visit(app)
    big = b"x" * (demo.MAX_BODY_BYTES + 1)
    assert b.post("/api/study-sessions", content=big).status_code == 413

    def chunks():
        for _ in range(70):
            yield b"x" * 1024

    assert b.post("/api/study-sessions", content=chunks()).status_code == 413


def test_too_many_requests(app):
    app.state.visits.requests = demo.RateLimit(3, 60)
    b = browser(app)
    assert [b.get("/api/auth/me").status_code for _ in range(4)] == [401, 401, 401, 429]
    assert b.get("/api/health").status_code == 200


def test_a_visit_has_a_size_limit(app, monkeypatch):
    monkeypatch.setattr(demo, "MAX_PAGES", 1)  # SQLite then allows no growth at all
    b = visit(app)
    replies = [b.post("/api/study-sessions", json={**ENTRY, "context_text": "x" * 2000}) for _ in range(20)]
    assert replies[-1].status_code == 409 and "hold any more" in replies[-1].json()["detail"]
    assert b.get("/api/bank").status_code == 200


def test_rate_limit_window():
    now = [0.0]
    limit = demo.RateLimit(2, 10, clock=lambda: now[0])
    assert [limit.allow("a"), limit.allow("a"), limit.allow("a"), limit.allow("b")] == [True, True, False, True]
    now[0] = 10.0
    assert limit.allow("a")
    limit.forget_old()
    assert set(limit._events) == {"a"}


# ---------- routes ----------


def test_only_listed_routes_exist(app, client):
    from fastapi.routing import APIRoute

    def routes(a):
        found = set()
        for r in a.routes:
            if isinstance(r, APIRoute):
                found |= {(m, r.path) for m in r.methods}
            elif nested := getattr(r, "original_router", None):  # how FastAPI keeps an included router
                found |= routes(nested)
        return found

    ours = {("POST", "/api/demo/start"), ("GET", "/api/demo"), ("GET", "/api/health")}
    assert routes(app) == demo.ROUTES | ours
    assert demo.ROUTES <= routes(client.app)  # no typo in the list


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/auth/login"), ("POST", "/api/auth/change-password"), ("POST", "/api/settings/reset"),
    ("GET", "/api/settings/api-keys"), ("POST", "/api/settings/api-keys"), ("GET", "/api/v1/words"),
    ("POST", "/api/v1/study-sessions"), ("POST", "/api/assessments/1/items/1/audio"),
    ("GET", "/docs"), ("GET", "/openapi.json"),
])
def test_blocked_routes(app, client, method, path):
    b = visit(app)
    assert b.request(method, path).status_code in (404, 405)
    assert client.request(method, path).status_code not in (404, 405)  # still there without the demo


def test_the_demo_is_off_by_default(client):
    assert client.post("/api/demo/start").status_code == 404
    assert "x-frame-options" not in client.get("/api/health").headers


# ---------- grading ----------


def sentence_quiz(b):
    quiz = b.post("/api/assessments", json={"focus": "SENTENCES"})
    if quiz.status_code != 201:
        return quiz
    quiz = quiz.json()
    return b.post(f"/api/assessments/{quiz['id']}/submit", json={
        "answers": [{"item_id": i["id"], "text": "Yo hablo en mi casa."} for i in quiz["items"]]})


TERMS = {**ENTRY, "terms": ["hablar - to speak", "casa - house", "comer - to eat"]}


def learner(app, address="203.0.113.1", device=None):
    """A visit with words to quiz. ``device`` is an earlier browser to carry on as."""
    b = browser(app, address)
    if device:
        b.cookies.set(demo.DEVICE_COOKIE, device.cookies[demo.DEVICE_COOKIE])
    assert b.post("/api/demo/start").status_code == 204
    b.headers["X-CSRF-Token"] = b.get("/api/auth/me").json()["csrf_token"]
    assert b.post("/api/study-sessions", json=TERMS).status_code == 201
    return b


def test_graded_quizzes_are_limited_per_device(app):
    a = learner(app)
    assert [sentence_quiz(a).json()["status"] for _ in range(demo.QUIZZES_PER_DEVICE)] == ["GRADED"] * 5
    assert app.state.model.calls == 15  # three sentences each, which count as one quiz
    assert sentence_quiz(a).status_code == 503
    assert a.get("/api/system/status").json()["model"] == "down"
    mixed = a.post("/api/assessments", json={"focus": "MIXED"})  # quizzes go on without the sentence
    assert mixed.status_code == 201 and "WRITE" not in {i["item_type"] for i in mixed.json()["items"]}

    again = learner(app, "203.0.113.9", device=a)  # a new visit from another network is still the same browser
    assert again.get("/api/system/status").json()["model"] == "down"
    assert sentence_quiz(learner(app)).json()["status"] == "GRADED"  # someone else on the first network

    app.state.visits._now.time += timedelta(days=1)
    assert sentence_quiz(learner(app, device=a)).json()["status"] == "GRADED"


def test_graded_quizzes_are_limited_per_address(app, monkeypatch):
    monkeypatch.setattr(demo, "QUIZZES_PER_ADDRESS", 3)
    a, b = learner(app), learner(app)
    assert [sentence_quiz(x).json()["status"] for x in (a, b, a)] == ["GRADED"] * 3
    assert sentence_quiz(a).status_code == sentence_quiz(b).status_code == 503
    assert sentence_quiz(learner(app)).status_code == 503  # clearing cookies doesn't help
    assert sentence_quiz(learner(app, "203.0.113.2")).json()["status"] == "GRADED"


def test_daily_quizzes_survive_a_restart_and_are_forgotten_the_next_day(tmp_path):
    clock, path = Clock(), tmp_path / "s.db"
    clock.time = datetime(2026, 1, 30, 12, tzinfo=timezone.utc)
    for _ in range(demo.QUIZZES_PER_DEVICE):
        demo.DailyQuizzes(path, now=clock).take("phone", "203.0.113.1")
    quizzes = demo.DailyQuizzes(path, now=clock)
    with pytest.raises(ModelUnavailable, match="today's 5"):
        quizzes.take("phone", "203.0.113.1")
    assert quizzes.any_left("laptop", "203.0.113.1")

    def rows():
        with demo.closing(db.connect(path)) as conn:
            return [tuple(r) for r in conn.execute("SELECT who, used FROM graded_quizzes")]

    assert [used for _, used in rows()] == [5, 5] and "203.0.113.1" not in str(rows())
    clock.time += timedelta(days=1)
    assert quizzes.any_left("phone", "203.0.113.1") and rows() == []


def test_two_quizzes_cannot_both_be_the_last(tmp_path):
    quizzes = demo.DailyQuizzes(tmp_path / "s.db")

    def take(_):
        try:
            quizzes.take("phone", "203.0.113.1")
            return True
        except ModelUnavailable:
            return False

    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(take, range(24))) == demo.QUIZZES_PER_DEVICE


def test_ipv4_written_as_ipv6_is_not_one_shared_address(app):
    keys = {app.state.visits.address_key(Request({"type": "http", "headers": [(b"x-address", a)]}))
            for a in (b"::ffff:203.0.113.1", b"203.0.113.1", b"::ffff:203.0.113.2")}
    assert len(keys) == 2


def test_a_mixed_quiz_ends_on_a_sentence_only_in_the_demo(app, client):
    b = visit(app)
    b.post("/api/study-sessions", json={**ENTRY, "terms": ["hablar - to speak", "casa - house", "comer - to eat"]})
    b.patch("/api/settings", json={"quiz_items": 3})
    for _ in range(8):
        types = [i["item_type"] for i in b.post("/api/assessments", json={"focus": "MIXED"}).json()["items"]]
        assert len(types) == 3 and types.count("WRITE") == 1 and types[-1] == "WRITE"
    assert b.get("/api/health").json()["demo"] is True
    assert client.get("/api/health").json()["demo"] is False


def test_the_limit_holds_when_a_quiz_was_made_before_it_was_reached(app, monkeypatch):
    b = learner(app)
    monkeypatch.setattr(demo, "QUIZZES_PER_DEVICE", 1)
    early = b.post("/api/assessments", json={"focus": "SENTENCES"}).json()
    assert sentence_quiz(b).json()["status"] == "GRADED"
    late = b.post(f"/api/assessments/{early['id']}/submit", json={
        "answers": [{"item_id": i["id"], "text": "Yo hablo en mi casa."} for i in early["items"]]}).json()
    assert late["status"] == "SUBMITTED" and "AI-graded" in late["grading_error"]
    assert b.post(f"/api/assessments/{early['id']}/grade").json()["status"] == "SUBMITTED"
    assert app.state.model.calls == 3


def test_retrying_a_quiz_is_free_but_not_forever(app, monkeypatch):
    b, calls = learner(app), []

    def broken(*_, **__):
        calls.append(1)
        raise ModelUnavailable("Busy.")

    monkeypatch.setattr(app.state.model, "chat_json", broken)
    quiz = sentence_quiz(b).json()
    for _ in range(10):
        quiz = b.post(f"/api/assessments/{quiz['id']}/grade").json()
    assert len(calls) == demo.CALLS_PER_QUIZ and "too many times" in quiz["grading_error"]
    monkeypatch.undo()
    with demo.closing(db.connect(app.state.visits.quizzes._path)) as conn:
        assert [r[0] for r in conn.execute("SELECT used FROM graded_quizzes")] == [1, 1]


# ---------- the bot check ----------


def turnstile(reply):
    return Turnstile("secret", transport=httpx.MockTransport(reply))


def test_a_visit_needs_the_bot_check(app):
    seen = []

    def reply(request):
        seen.append(json.loads(request.content))
        ok = seen[-1]["response"] == "good"
        return httpx.Response(200, json={"success": ok, "error-codes": [] if ok else ["invalid-input-response"]})

    app.state.turnstile = turnstile(reply)
    b = browser(app)
    for body in (None, {}, {"turnstile_token": "bad"}):
        assert b.post("/api/demo/start", json=body).status_code == 403
    assert b.post("/api/demo/start", json={"turnstile_token": "x" * 3000}).status_code == 422
    assert files(app) == [] and not b.cookies
    assert b.post("/api/demo/start", json={"turnstile_token": "good"}).status_code == 204
    assert b.post("/api/demo/start").status_code == 204  # carrying on needs no second check
    assert seen == [{"secret": "secret", "response": "bad"}, {"secret": "secret", "response": "good"}]


def _unreachable(request):
    raise httpx.ConnectError("down", request=request)


@pytest.mark.parametrize("reply", [
    _unreachable,
    lambda r: httpx.Response(502, text="<html>"),
    lambda r: httpx.Response(200, json=[]),
    lambda r: httpx.Response(200, json={"success": False, "error-codes": ["invalid-input-secret"]}),
])
def test_no_visit_starts_while_the_bot_check_is_down(app, reply):
    app.state.turnstile = turnstile(reply)
    assert browser(app).post("/api/demo/start", json={"turnstile_token": "t"}).status_code == 503
    assert files(app) == []


def test_the_bot_check_settings(demo_settings):
    with pytest.raises(ValueError, match="TURNSTILE"):
        create_app(replace(demo_settings, demo_turnstile_site_key="site"), model=FakeModel())
    both = replace(demo_settings, demo_turnstile_site_key="site", demo_turnstile_secret="hidden")
    assert "hidden" not in repr(both)
    with TestClient(app := create_app(both, model=FakeModel())) as c:
        assert app.state.turnstile
        assert c.get("/api/demo").json() == {"turnstile_site_key": "site", "waitlist_url": ""}


def test_the_waitlist_link_must_be_a_web_address(demo_settings):
    with pytest.raises(ValueError, match="WAITLIST"):
        create_app(replace(demo_settings, demo_waitlist_url="javascript:alert(1)"), model=FakeModel())


# ---------- totals ----------


def totals(settings):
    with demo.closing(db.connect(settings.demo_counts_path)) as conn:
        return [tuple(r) for r in conn.execute("SELECT * FROM demo_days ORDER BY day")]


def test_visits_are_counted_when_they_end(app, demo_settings, monkeypatch):
    monkeypatch.setattr(demo, "QUIZZES_PER_DEVICE", 2)
    clock = app.state.visits._now
    clock.time = datetime(2030, 5, 1, 23, tzinfo=timezone.utc)
    visit(app)
    b = learner(app)
    sentence_quiz(b), sentence_quiz(b), sentence_quiz(b)
    b.post("/api/assessments", json={"focus": "MIXED"})  # never finished
    clock.time += timedelta(hours=demo.VISIT_HOURS)
    app.state.visits.sweep()
    app.state.visits.sweep()
    assert totals(demo_settings) == [("2030-05-01", 2, 1, 2, 2, 1)]  # the day they started


def test_sample_quizzes_are_not_counted(app, demo_settings):
    with demo.closing(db.connect(demo_settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO assessments (user_id, language_code, status) SELECT id, 'es', 'GRADED' FROM users")
    visit(app)
    app.state.visits.clear()
    assert [t[1:4] for t in totals(demo_settings)] == [(1, 0, 0)]


def test_a_restart_counts_open_visits_and_survives_a_broken_one(demo_settings, monkeypatch, capsys):
    with TestClient(app := create_app(demo_settings, model=FakeModel())):
        visit(app)
        (app.state.visits._dir / "broken.db").write_bytes(b"not a database")
    assert [t[1] for t in totals(demo_settings)] == [1]
    monkeypatch.setenv("LANGUAGEAI_DATA_DIR", str(demo_settings.data_dir))
    monkeypatch.delenv("LANGUAGEAI_DEMO_SPENDING_PATH", raising=False)
    assert manage.main(["demo-stats"]) == 0
    header, row = capsys.readouterr().out.splitlines()
    assert "finished a quiz" in header and row.split()[1:] == ["1", "0", "0", "0", "0"] and len(header) == len(row)
    monkeypatch.setenv("LANGUAGEAI_DATA_DIR", str(demo_settings.data_dir / "nowhere"))
    assert manage.main(["demo-stats"]) == 1


# ---------- spending ----------


def test_spending_is_reserved_settled_and_survives_a_restart(tmp_path):
    clock = Clock()
    clock.time = datetime(2026, 1, 30, 23, 59, tzinfo=timezone.utc)

    def limit():
        return demo.SpendingLimit(tmp_path / "s.db", 0.50, 0.80, now=clock)

    ticket = limit().reserve(400_000)
    with pytest.raises(BudgetSpent):
        limit().reserve(100_001)
    clock.time += timedelta(minutes=2)  # settled after midnight, on the day it was reserved
    limit().settle(ticket, 350_000)
    limit().reserve(450_000)  # a new day, the same month
    with pytest.raises(BudgetSpent):
        limit().reserve(1)
    assert not limit().has_room()
    clock.time += timedelta(days=1)  # a new month
    assert clock.time.month == 2 and limit().has_room()


def test_two_calls_cannot_both_take_the_last_of_the_budget(tmp_path):
    limit = demo.SpendingLimit(tmp_path / "s.db", 0.10, 1)

    def take(_):
        try:
            return bool(limit.reserve(30_000))
        except BudgetSpent:
            return False

    with ThreadPoolExecutor(12) as pool:
        assert sum(pool.map(take, range(24))) == 3


# ---------- the Claude client ----------

SCHEMA = reply_schema(["ser"])


def claude(tmp_path, reply, daily=0.5):
    """A client whose network is ``reply``, a function from request to response."""
    budget = demo.SpendingLimit(tmp_path / "s.db", daily, 4)
    http = httpx2.Client(transport=httpx2.MockTransport(reply))
    return ClaudeClient("key", budget, http_client=http), budget


def spent(budget):
    with demo.closing(demo.db.connect(budget._path)) as conn:
        return conn.execute("SELECT COALESCE(SUM(amount), 0) FROM spending").fetchone()[0]


def message(text="{}", stop="end_turn"):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": stop,
        "stop_sequence": None, "usage": {"input_tokens": 700, "output_tokens": 300},
        "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": text}]})


def test_claude_request_and_cost(tmp_path):
    seen = []

    def reply(request):
        seen.append(json.loads(request.content))
        return message('{"a": 1}')

    client, budget = claude(tmp_path, reply)
    assert client.chat_json("sys", "user", SCHEMA) == '{"a": 1}'
    body = seen[0]
    assert body["model"] == "claude-haiku-5-5" and body["system"] == "sys"
    assert "minLength" not in body["output_config"]["format"]["schema"]["properties"]["feedback"]
    assert not {"temperature", "top_p", "top_k"} & set(body)
    assert spent(budget) == cost(700, 300) == 220


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_claude_unusable_answers(tmp_path, stop):
    client, budget = claude(tmp_path, lambda r: message(stop=stop))
    with pytest.raises(ModelUnavailable):
        client.chat_json("s", "u", SCHEMA)
    assert spent(budget) == 220 and client.status() == "ok"


@pytest.mark.parametrize(("status", "after"), [(400, "down"), (401, "down"), (429, "ok"), (500, "ok"), (529, "ok")])
def test_claude_errors_cost_nothing_and_are_not_retried(tmp_path, status, after):
    calls = []

    def reply(request):
        calls.append(1)
        return httpx2.Response(status, json={"type": "error", "error": {
            "type": "invalid_request_error", "message": "You have reached your specified API usage limits."}})

    client, budget = claude(tmp_path, reply)
    with pytest.raises(ModelUnavailable) as caught:
        client.chat_json("s", "u", SCHEMA)
    assert "usage limits" not in str(caught.value)
    assert (len(calls), spent(budget), client.status()) == (1, 0, after)


def test_claude_timeout_keeps_the_reservation(tmp_path):
    def reply(request):
        raise httpx2.ReadTimeout("slow", request=request)

    client, budget = claude(tmp_path, reply)
    with pytest.raises(ModelUnavailable, match="too long"):
        client.chat_json("s", "u", SCHEMA)
    assert spent(budget) > cost(1000, 2048)


def test_claude_is_not_called_without_budget_or_key(tmp_path):
    def reply(request):
        raise AssertionError("called")

    client, _ = claude(tmp_path, reply, daily=0.001)
    assert client.status() == "down"
    with pytest.raises(BudgetSpent):
        client.chat_json("s", "u", SCHEMA)
    unset = ClaudeClient("", None)
    assert unset.status() == "down"
    with pytest.raises(ModelUnavailable):
        unset.chat_json("s", "u", SCHEMA)
