"""The demo's sample learner."""

import copy
import importlib.util
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, demo_sample, progression, rules
from app.config import Settings
from app.lexicon.analyze import tokens
from app.lexicon.verbs import VerbData
from app.main import create_app
from app.practice import boss, compose

NOW = datetime(2026, 3, 10, 9, 30, tzinfo=timezone.utc)
VERBS = ("vivir,salir,desayunar,pedir,querer,viajar,llegar,extrañar,volver,comprar,comer,cocinar,descansar,soñar,"
         "olvidar,poder,alquilar,necesitar,visitar,empezar,creer,crear,tener,cenar,contar,doler,llamar,hacer,ser,"
         "estar,ir,traer,pasar,gustar,llevar,quedar,ver,verse,cambiar,trabajar,salar,podar")


@pytest.fixture(scope="module")
def verbs_path(tmp_path_factory, verb_builder):
    out = tmp_path_factory.mktemp("sample") / "verbs.db"
    verb_builder(out, VERBS.split(","))
    return out


@pytest.fixture(scope="module")
def sample(tmp_path_factory, verbs_path):
    path = tmp_path_factory.mktemp("sample") / "sample.db"
    demo_sample.build(path, VerbData(verbs_path), NOW, timezone.utc)
    with closing(db.connect(path)) as conn:
        yield conn


def test_it_is_well_under_the_next_boss(sample):
    """A visitor must not reach a battle: the demo leaves battles out."""
    xp = progression.total_xp(sample, 1)
    held = boss.held_rank_index(sample, 1, xp)
    assert held == len(demo_sample.BOSS_DAYS) == 4
    most_in_a_visit = rules.DAILY_XP_CAP["STUDY_SESSION"] + rules.DAILY_XP_CAP["ASSESSMENT"] + rules.DAILY_XP_CAP["WARMUP"]
    assert xp + 2 * most_in_a_visit < rules.RANKS[held + 1][0]  # twice, because a visit can span midnight
    assert boss.state(sample, 1, xp, NOW)["status"] == "NONE"


def test_the_streak_runs_until_yesterday(sample):
    progress = progression.progress(sample, 1, NOW, timezone.utc)
    assert progress["streak"]["current"] == 5 and not progress["streak"]["active_today"]


def test_no_date_gives_the_build_away(sample):
    """Nothing later than yesterday, except when words are next due."""
    limit = db.utc_timestamp(NOW.replace(hour=0, minute=0))
    for table, column in [*demo_sample._STAMPS, ("study_sessions", "completed_at"), ("assessments", "submitted_at"),
                          ("assessments", "graded_at"), ("assessment_items", "answered_at"), ("xp_events", "created_at"),
                          ("bank_entries", "created_at")]:
        late = sample.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} >= ?", (limit,)).fetchone()[0]
        assert late == 0, (table, column)
    first = sample.execute("SELECT MIN(completed_at) FROM study_sessions").fetchone()[0]
    assert first.startswith((NOW - timedelta(days=40)).date().isoformat())


def test_everything_is_finished_and_has_a_meaning(sample):
    assert sample.execute("SELECT COUNT(*) FROM assessments WHERE status != 'GRADED'").fetchone()[0] == 0
    assert sample.execute("SELECT COUNT(*) FROM lexemes WHERE enrich_status = 'pending'").fetchone()[0] == 0
    assert sample.execute("SELECT COUNT(*) FROM bank_entries WHERE translation_status = 'pending'").fetchone()[0] == 0
    assert sample.execute("SELECT COUNT(*) FROM study_sessions").fetchone()[0] == len(demo_sample.SESSIONS)


def test_every_word_has_a_sentence_of_the_learners_own(sample, verbs_path):
    """The sample learner answers "write a sentence" questions with it."""
    entries = compose.load_entries(sample, VerbData(verbs_path), 1)
    assert not [e.headword for e in entries if not any(x.source == "LEARNER" for x in e.examples)]


def test_every_session_uses_its_own_words():
    """At least one of its words appears in its sentences, so there is always something to quiz on."""
    for *_, terms, sentences in demo_sample.SESSIONS:
        said = set(tokens(" ".join(sentences)))
        assert any(set(tokens(t.split(" - ")[0])) & said for t in terms), terms


def test_saved_words_carry_their_licences():
    saved = json.loads(demo_sample.WORDS_PATH.read_text())
    assert len(saved["licences"]) == 2 and saved["lookups"]
    assert {w["source"] for w in saved["lookups"]} == {"WIKTIONARY", "TATOEBA"}


def test_the_saved_words_leave_out_what_the_script_excludes():
    path = Path(__file__).resolve().parents[1] / "scripts" / "fetch_demo_words.py"
    spec = importlib.util.spec_from_file_location("fetch_demo_words", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    for w in json.loads(demo_sample.WORDS_PATH.read_text())["lookups"]:
        assert script.curate(w["source"], copy.deepcopy(w["body"])) == w["body"], w["key"]


def test_a_visit_opens_on_it(tmp_path, verbs_path):
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "none", verb_data_path=verbs_path, demo=True)
    with TestClient(create_app(settings)) as c:
        assert c.post("/api/demo/start").status_code == 204
        c.headers["X-CSRF-Token"] = c.get("/api/auth/me").json()["csrf_token"]
        today = c.post("/api/today", json={}).json()
        assert today["state"] == "question" and len(today["warmup"]["items"]) == demo_sample.QUIZ_LENGTH
        assert c.get("/api/bank").json()["total"] > 50
        assert c.get("/api/progress").json()["streak"]["current"] == 5
