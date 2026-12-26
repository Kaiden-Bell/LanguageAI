"""The public API: keys, what they open, and what they don't."""

import pytest

from app import manage
from app.security import hash_token

SESSION = {
    "activity_type": "READING", "duration_minutes": 25, "terms": ["quisiera", "la maleta"],
    "meanings": {"quisiera": "I would like"}, "sentences": ["Quisiera una maleta."],
}


@pytest.fixture
def key(authed):
    r = authed.post("/api/settings/api-keys", json={"name": "Assistant"})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def api(authed, key):
    """A client with the key and nothing else: no cookie, no CSRF token."""
    from fastapi.testclient import TestClient
    return TestClient(authed.app, headers={"Authorization": f"Bearer {key['key']}"})


def words(client, **params):
    return client.get("/api/v1/words", params=params).json()


def test_only_a_valid_key_opens_the_api(authed, api):
    assert api.get("/api/v1/words").status_code == 200
    for headers in ({}, {"Authorization": "Bearer sr_wrong"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        r = authed.get("/api/v1/words", headers=headers)  # signed in, which doesn't count here
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
        assert authed.post("/api/v1/study-sessions", json=SESSION, headers=headers).status_code == 401


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/bank"), ("POST", "/api/study-sessions"), ("GET", "/api/settings"), ("GET", "/api/settings/api-keys"),
    ("POST", "/api/settings/api-keys"), ("POST", "/api/settings/reset"), ("GET", "/api/auth/me"),
])
def test_a_key_opens_nothing_else(api, method, path):
    assert api.request(method, path).status_code == 401


def test_sessions_are_listed_newest_first_and_in_pages(api):
    assert api.get("/api/v1/study-sessions").json() == {"total": 0, "items": []}
    for n in range(5):
        api.post("/api/v1/study-sessions", json={**SESSION, "context_text": f"entry {n}"})
    first, second = (api.get("/api/v1/study-sessions", params={"limit": 2, "offset": o}).json() for o in (0, 2))
    assert first["total"] == second["total"] == 5
    assert [i["context_text"] for i in first["items"] + second["items"]] == [f"entry {n}" for n in (4, 3, 2, 1)]
    for limit in (0, 101):
        assert api.get("/api/v1/study-sessions", params={"limit": limit}).status_code == 422


def test_the_key_is_shown_once_and_stored_as_a_hash(authed, key, raw_db):
    assert key["key"].startswith("sr_") and key["key"].startswith(key["prefix"])
    listed = authed.get("/api/settings/api-keys").json()
    assert [k["name"] for k in listed] == ["Assistant"] and "key" not in listed[0] and listed[0]["last_used_at"] is None
    row = dict(raw_db.execute("SELECT * FROM api_keys").fetchone())
    assert row["key_hash"] == hash_token(key["key"]) and key["key"] not in map(str, row.values())


def test_a_revoked_key_stops_working(authed, api, key):
    assert api.get("/api/v1/words").status_code == 200
    assert authed.get("/api/settings/api-keys").json()[0]["last_used_at"]
    assert authed.delete(f"/api/settings/api-keys/{key['id']}").status_code == 204
    assert api.get("/api/v1/words").status_code == 401
    assert authed.delete(f"/api/settings/api-keys/{key['id']}").status_code == 404


def test_keys_need_a_name_and_a_csrf_token(authed):
    assert authed.post("/api/settings/api-keys", json={"name": "  "}).status_code == 422
    assert authed.post("/api/settings/api-keys", json={"name": "x"}, headers={"X-CSRF-Token": "no"}).status_code == 403


def test_resetting_a_lost_password_revokes_keys(api, raw_db):
    manage.reset_owner_password(raw_db)
    assert api.get("/api/v1/words").status_code == 401


def test_adding_words(api, authed):
    r = api.post("/api/v1/words", json={"words": [
        {"spanish": "quieres", "meaning": "you want"}, {"spanish": "te extraño"}, {"spanish": "the"},
        {"spanish": "once", "meaning": "eleven"}]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert [(w["spanish"], w["headword"], w["kind"], w["already_known"]) for w in body["added"]] == [
        ("quieres", "querer", "WORD", False), ("te extraño", "te extraño", "PHRASE", False), ("once", "once", "WORD", False)]
    assert [w["spanish"] for w in body["skipped"]] == ["the"] and "English" in body["skipped"][0]["reason"]
    assert authed.get("/api/progress").json()["total_xp"] == 0
    found = words(api, q="quieren")["items"]
    assert [(w["headword"], w["forms_seen"]) for w in found] == [("querer", ["quieres"])]


def test_adding_a_word_again_keeps_the_learners_meaning(api):
    api.post("/api/v1/words", json={"words": [{"spanish": "maleta", "meaning": "suitcase"}]})
    again = api.post("/api/v1/words", json={"words": [{"spanish": "maleta", "meaning": "bag"}]}).json()
    assert again["added"][0]["already_known"] is True
    assert [(w["headword"], w["translation"]) for w in words(api)["items"]] == [("maleta", "suitcase")]


@pytest.mark.parametrize("body", [
    {"words": []}, {"words": [{"spanish": " "}]}, {"words": [{"spanish": "x" * 101}]}, {"words": [{"spanish": "a\u0000b"}]},
    {"words": [{"spanish": "pan"}] * 51}, {"words": [{"spanish": "pan", "xp": 5}]}, {"words": ["pan"]},
])
def test_words_that_make_no_sense_are_rejected(api, body):
    assert api.post("/api/v1/words", json=body).status_code == 422


def test_a_session_logged_here_is_the_same_as_one_logged_in_the_app(api, authed):
    there = authed.post("/api/study-sessions", json={"mode": "SELF_STUDY", **SESSION}).json()
    entries = authed.get("/api/bank").json()["counts"]
    r = api.post("/api/v1/study-sessions", json=SESSION)
    assert r.status_code == 201, r.text
    here = r.json()
    varying = {"id", "created_at", "completed_at"}
    assert {k: v for k, v in here.items() if k not in varying} == {k: v for k, v in there.items() if k not in varying}
    assert authed.get("/api/bank").json()["counts"] == entries
    listed = api.get("/api/v1/study-sessions", params={"limit": 1}).json()
    assert listed["total"] == 2 and listed["items"][0]["id"] == here["id"]
    assert api.post("/api/v1/study-sessions", json={**SESSION, "sentences": []}).status_code == 422


def test_analytics_match_what_the_app_shows(api, authed):
    api.post("/api/v1/study-sessions", json=SESSION)
    for period, points in (("7d", 7), ("30d", 30), ("all", 1)):
        body = api.get("/api/v1/analytics", params={"period": period}).json()
        shown = authed.get("/api/progress/analytics", params={"period": period}).json()
        assert body["study_minutes"] == 25 and body["sessions"] == 1 and len(body["activity"]) == points
        assert body["xp"] == shown["summary"]["xp"] == body["total_xp"] > 0
        assert body["activity"] == shown["series"]
        assert body["rank"] == shown["progress"]["rank"]["name"]
        assert (body["streak_days"], body["active_today"]) == (1, True)
    assert api.get("/api/v1/analytics", params={"period": "1y"}).status_code == 422
    assert authed.get("/api/v1/analytics").status_code == 401


def test_the_schema_describes_this_api_only(client):
    schema = client.get("/api/v1/openapi.json").json()
    assert set(schema["paths"]) == {"/api/v1/words", "/api/v1/study-sessions", "/api/v1/analytics"}
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
