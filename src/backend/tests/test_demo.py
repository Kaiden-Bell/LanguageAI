"""The public demo: private visits, limits, spending and the Claude client."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx2
import pytest
from fastapi.testclient import TestClient

from app import db, demo
from app.assessment.feedback import reply_schema
from app.clients.claude import BudgetSpent, ClaudeClient, cost
from app.clients.model import ModelUnavailable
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

    ours = {("POST", "/api/demo/start"), ("GET", "/api/health")}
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


def test_ai_calls_are_limited_per_visit(app):
    entry = {**ENTRY, "terms": ["hablar - to speak", "casa - house", "comer - to eat"]}
    a = visit(app)
    a.post("/api/study-sessions", json=entry)
    assert [sentence_quiz(a).json()["status"] for _ in range(2)] == ["GRADED", "GRADED"]  # three sentences each
    assert app.state.model.calls == demo.AI_CALLS
    assert sentence_quiz(a).status_code == 503
    assert a.get("/api/system/status").json()["model"] == "down"
    mixed = a.post("/api/assessments", json={"focus": "MIXED"})  # quizzes go on without the sentence
    assert mixed.status_code == 201 and "WRITE" not in {i["item_type"] for i in mixed.json()["items"]}
    b = visit(app)
    b.post("/api/study-sessions", json=entry)
    assert b.get("/api/system/status").json()["model"] == "ok"
    assert sentence_quiz(b).json()["status"] == "GRADED"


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
    b = visit(app)
    b.post("/api/study-sessions", json={**ENTRY, "terms": ["hablar", "casa", "comer"]})
    monkeypatch.setattr(demo, "AI_CALLS", 1)
    quiz = sentence_quiz(b).json()
    assert quiz["status"] == "SUBMITTED" and "AI-graded" in quiz["grading_error"]
    assert b.post(f"/api/assessments/{quiz['id']}/grade").json()["status"] == "SUBMITTED"
    assert app.state.model.calls == 1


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
