"""Daily recap, warm-up and the skill profile."""

import json

from fastapi.testclient import TestClient

from app import rules
from app.main import create_app

from conftest import BOOTSTRAP_PASSWORD, NEW_PASSWORD, set_owner_password, sign_in
from test_assessments import FakeGrammar, FakeModel, correct_answer, log_study, xp_events  # noqa: F401
import pytest


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def api(settings, model):
    with TestClient(create_app(settings, model=model, grammar=FakeGrammar())) as c:
        set_owner_password(settings, BOOTSTRAP_PASSWORD)
        sign_in(c, BOOTSTRAP_PASSWORD)
        c.post("/api/auth/change-password", json={"current_password": BOOTSTRAP_PASSWORD, "new_password": NEW_PASSWORD})
        yield c


def finish(api, raw_db, quiz, wrong=()):
    body = quiz
    for item in quiz["items"]:
        text = "zzz" if item["id"] in wrong else correct_answer(raw_db, item)
        body = api.post(f"/api/assessments/{quiz['id']}/answers", json={"item_id": item["id"], "text": text}).json()
    return body


# ---------------------------------------------------------------- recap


def test_recap_with_no_history_is_an_honest_empty_state(api):
    assert api.get("/api/recap").json() == {"empty": True, "warmup_done_today": False}


def test_recap_shows_last_sessions_words_and_what_is_due(api):
    log_study(api, context_text="Canción: Te extraño", terms=["extrañan", "te extrañan mucho", "poder"])
    r = api.get("/api/recap").json()
    assert not r["empty"] and r["sessions"][0]["context_text"] == "Canción: Te extraño"
    assert {e["headword"] for e in r["sessions"][0]["entries"]} == {"extrañar", "te extrañan mucho", "poder"}
    assert r["due_count"] >= 3 and r["weak"] == [] and r["warmup_done_today"] is False
    assert r["last_quiz"] is None


def test_a_learner_back_after_a_week_still_sees_their_material(api, raw_db):
    log_study(api)
    raw_db.execute("UPDATE study_sessions SET created_at = '2026-01-01T10:00:00Z'")
    raw_db.commit()
    r = api.get("/api/recap").json()
    assert len(r["sessions"]) == 1 and r["sessions"][0]["entries"]


def test_missed_words_show_up_as_weak_in_the_recap(api, raw_db):
    log_study(api)
    q = api.post("/api/assessments", json={"focus": "MIXED"}).json()
    missed = next(i for i in q["items"] if i["item_type"] != "WRITE")
    finish(api, raw_db, q, wrong={missed["id"]})
    r = api.get("/api/recap").json()
    assert missed["entry_id"] in [w["id"] for w in r["weak"]]
    assert r["last_quiz"]["total"] == len(q["items"]) and r["last_quiz"]["correct"] == len(q["items"]) - 1


def test_reading_the_recap_pays_nothing(api, raw_db):
    log_study(api)
    before = raw_db.execute("SELECT COUNT(*) FROM xp_events").fetchone()[0]
    api.get("/api/recap")
    assert raw_db.execute("SELECT COUNT(*) FROM xp_events").fetchone()[0] == before


# ---------------------------------------------------------------- warm-up


def test_warmup_is_code_checked_and_works_with_the_model_down(api, model, raw_db):
    log_study(api)
    model.state = "down"
    w = api.post("/api/warmups", json={"listening": True})
    assert w.status_code == 201
    w = w.json()
    assert w["kind"] == "WARMUP" and w["items"] and all(i["item_type"] != "WRITE" for i in w["items"])
    done = finish(api, raw_db, w)
    assert done["status"] == "GRADED"
    assert model.count("grade") == 0


def test_only_the_first_warmup_of_the_day_pays_but_every_one_counts(api, raw_db):
    log_study(api)
    first = finish(api, raw_db, api.post("/api/warmups").json())
    n = len(first["items"])
    assert first["award"]["base_xp"] == rules.WARMUP_COMPLETION_XP + n * rules.WARMUP_XP_PER_CORRECT
    second = finish(api, raw_db, api.post("/api/warmups").json())
    assert second["award"]["base_xp"] == 0 and second["award"]["awarded_xp"] == 0
    assert len(xp_events(raw_db, "WARMUP")) == 2  # both recorded: the streak counts them
    assert api.get("/api/recap").json()["warmup_done_today"] is True
    # Warm-up XP has its own cap and does not use up quiz XP.
    assert first["award"]["awarded_xp"] <= rules.DAILY_XP_CAP["WARMUP"]


def test_warmup_needs_material(api):
    assert api.post("/api/warmups").status_code == 409


# ---------------------------------------------------------------- skills


def test_skills_start_unassessed_and_speaking_always_is(api):
    s = api.get("/api/progress/skills").json()
    assert {k["key"]: k["status"] for k in s["skills"]} == {
        "READING": "NOT_ASSESSED", "LISTENING": "NOT_ASSESSED", "WRITING": "NOT_ASSESSED", "SPEAKING": "NOT_ASSESSED"}
    assert all(k["score"] is None for k in s["skills"])


def test_each_skill_is_scored_from_its_own_answers(api, raw_db):
    log_study(api, terms=["poder", "viajar", "comer", "vivir", "hablar"])
    for _ in range(12):
        reading = api.get("/api/progress/skills").json()["skills"][0]
        if reading["answers"] >= rules.QUIZ_ITEMS + 8:
            break
        q = api.post("/api/assessments", json={"focus": "READING", "listening": False}).json()
        finish(api, raw_db, q, wrong={q["items"][0]["id"]})
    s = api.get("/api/progress/skills").json()
    reading = next(k for k in s["skills"] if k["key"] == "READING")
    assert reading["status"] == "ASSESSED" and 0 < reading["score"] < 1
    listening = next(k for k in s["skills"] if k["key"] == "LISTENING")
    assert listening["status"] == "NOT_ASSESSED" and listening["answers"] == 0  # reading never counts as listening
    grammar = next(a for a in s["areas"] if a["key"] == "GRAMMAR")
    assert grammar["answers"] > 0
    assert all(w["correct"] < w["total"] for w in grammar["weakest"])


def test_answer_keys_record_the_tense_for_grammar_questions(api, raw_db):
    log_study(api)
    q = api.post("/api/assessments", json={"focus": "GRAMMAR"}).json()
    for item in q["items"]:
        key = json.loads(raw_db.execute("SELECT answer_json FROM assessment_items WHERE id = ?", (item["id"],)).fetchone()[0])
        if item["item_type"] in ("FORM_ID", "CONJUGATE"):
            assert key["tense"]


# ---------------------------------------------------------------- today


def today(api, **body):
    r = api.post("/api/today", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_today_starts_by_asking_for_a_first_word(api):
    assert today(api) == {"state": "capture", "warmup": None, "due_tomorrow": 0}


def test_today_opens_on_a_sentence_the_learner_saved(api):
    log_study(api, context_text="A phone call home", terms=["extrañar", "poder", "viajar", "comer"],
              sentences=["Mis padres me extrañan mucho."])
    for _ in range(5):
        t = today(api)
        item = t["warmup"]["items"][0]
        assert t["state"] == "question" and item["item_type"] == "CLOZE"
        cloze = item["payload"]["cloze"]
        assert (cloze["before"], cloze["after"]) == ("Mis padres me ", " mucho.")
        assert item["payload"]["hint"] == "extrañar"
        assert item["payload"]["saved"]["context"] == "A phone call home"


def test_one_saved_word_is_enough_for_a_warmup(api, raw_db):
    log_study(api, terms=["extrañar"], sentences=["Te extraño."])
    warmup = today(api)["warmup"]
    assert len(warmup["items"]) >= 1
    assert finish(api, raw_db, warmup)["status"] == "GRADED"


def test_coming_back_carries_on_with_the_same_warmup(api, raw_db):
    log_study(api)
    first = today(api)["warmup"]
    assert today(api)["warmup"]["id"] == first["id"]
    item = first["items"][0]
    api.post(f"/api/assessments/{first['id']}/answers", json={"item_id": item["id"], "text": "zzz"})
    # Once started it stays, even if words are added; the warm-up page carries on with it too.
    raw_db.execute("UPDATE assessments SET created_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-1 second')")
    raw_db.commit()
    log_study(api, terms=["hablar"])
    again = api.post("/api/warmups").json()
    assert again["id"] == first["id"] and again["items"][0]["response_text"] == "zzz"


def test_an_unstarted_warmup_is_rebuilt_when_something_changed(api, raw_db):
    session = log_study(api, sentences=["Mis padres me extrañan mucho."], terms=["extrañar", "poder", "viajar"])

    def older():
        # Timestamps are whole seconds, so step back rather than wait.
        raw_db.execute("UPDATE assessments SET created_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-1 second')")
        for table in ("bank_entries", "study_sessions"):
            raw_db.execute(f"UPDATE {table} SET created_at = '2026-01-01T00:00:00Z'")
        raw_db.commit()

    first = today(api)["warmup"]["id"]
    older()
    assert today(api)["warmup"]["id"] == first
    log_study(api, terms=["hablar"], sentences=["Hablo con mi madre."])
    second = today(api)["warmup"]["id"]
    assert second != first
    older()
    api.patch("/api/settings", json={"warmup_items": 3})
    third = today(api)["warmup"]
    assert third["id"] != second and len(third["items"]) == 3
    older()
    raw_db.execute("UPDATE user_settings SET updated_at = '2026-01-01T00:00:00Z'")
    raw_db.commit()
    saved = [i["payload"]["saved"]["session_id"] for i in third["items"] if "saved" in i["payload"]]
    assert today(api)["warmup"]["id"] == third["id"]
    assert api.delete(f"/api/study-sessions/{saved[0]}").status_code < 300
    assert today(api)["warmup"]["id"] != third["id"]


def test_a_corrected_sentence_is_not_asked_about_as_it_was(api):
    session = log_study(api, terms=["poder"], sentences=["No puedo dormr."])
    session_id = session["id"]
    assert "dormr" in json.dumps(today(api)["warmup"])
    assert api.patch(f"/api/study-sessions/{session_id}", json={"sentences": ["No puedo dormir."]}).status_code == 200
    asked = json.dumps(today(api)["warmup"])
    assert "dormr" not in asked and "dormir" in asked


def test_correcting_a_session_keeps_a_started_warmup(api):
    log_study(api)
    warmup = today(api)["warmup"]
    api.post(f"/api/assessments/{warmup['id']}/answers", json={"item_id": warmup["items"][0]["id"], "text": "zzz"})
    session_id = api.get("/api/study-sessions").json()["items"][0]["id"]
    api.patch(f"/api/study-sessions/{session_id}", json={"context_text": "A call"})
    assert api.post("/api/warmups").json()["id"] == warmup["id"]


def test_yesterdays_unfinished_warmup_is_left_behind(api, raw_db):
    log_study(api)
    first = today(api)["warmup"]
    api.post(f"/api/assessments/{first['id']}/answers", json={"item_id": first["items"][0]["id"], "text": "zzz"})
    raw_db.execute("UPDATE assessments SET created_at = '2026-01-01T10:00:00Z'")
    raw_db.commit()
    assert today(api)["warmup"]["id"] != first["id"]


def test_a_device_without_a_voice_is_not_handed_listening_questions(api):
    log_study(api, terms=["poder", "viajar", "comer", "vivir", "hablar"])
    listening = {"LISTEN_PICK", "DICTATION"}
    for _ in range(8):
        today(api, listening=True)
        assert not listening & {i["item_type"] for i in today(api, listening=False)["warmup"]["items"]}


def test_a_finished_warmup_ends_the_day_until_tomorrow(api, raw_db):
    log_study(api)
    warmup = today(api)["warmup"]
    finish(api, raw_db, warmup)
    done = today(api)
    assert done["state"] == "done" and done["warmup"]["id"] == warmup["id"]
    assert done["due_tomorrow"] >= len(warmup["items"])  # a first right answer comes back the next day
    raw_db.execute("UPDATE assessments SET graded_at = '2026-01-01T10:00:00Z'")
    raw_db.commit()
    assert today(api)["state"] == "question"
