"""The demo's sample learner: six weeks of invented study, ending yesterday.

It is made with the app's own code (sessions, quizzes, warm-ups, boss battles), so everything in the demo
adds up. The words, sentences and history are made up. Definitions and example sentences are real, from
demo_words.json (scripts/fetch_demo_words.py), because the demo itself never looks anything up.
"""

import json
import random
import sqlite3
from contextlib import closing
from datetime import datetime, time, timedelta
from pathlib import Path

from . import db, progression, study, user_settings
from .assessment import grade as grading
from .lexicon.enrich import Enricher
from .lexicon.verbs import VerbData
from .owner import bootstrap_owner
from .practice import answer as answering
from .practice import boss, compose
from .schemas import StudySessionIn

WORDS_PATH = Path(__file__).with_name("demo_words.json")
QUIZ_LENGTH = 3
CORRECT = 0.82  # how often the sample learner is right

# (days ago, activity, minutes, where, terms, sentences)
SESSIONS = [
    (40, "CLASS", 30, "First class: introducing myself",
     ["me llamo - my name is", "vivir - to live", "trabajo - work, job", "ciudad - city"],
     ["Me llamo Sam y vivo en una ciudad pequeña.", "Mi trabajo está lejos de casa."]),
    (38, "LISTENING", 20, "A podcast about mornings",
     ["desayunar - to have breakfast", "temprano - early", "siempre - always", "salir - to go out, to leave"],
     ["Siempre desayuno temprano.", "Salgo de casa a las ocho."]),
    (36, "SPEAKING", 20, "Daily check: ordering in a café",
     ["pedir - to order, to ask for", "la cuenta - the bill", "para llevar - to take away"],
     ["Quisiera un café para llevar, por favor.", "Siempre pido lo mismo.", "¿Me trae la cuenta?"]),
    (33, "READING", 25, "A short story about a family",
     ["hermano - brother", "mayor - older", "querer - to want, to love", "juntos - together"],
     ["Mi hermano mayor vive en Sevilla.", "Queremos pasar el verano juntos."]),
    (31, "WATCHING", 30, "A travel show about Cantabria",
     ["viajar - to travel", "playa - beach", "tren - train", "llegar - to arrive"],
     ["Viajamos en tren hasta la playa.", "El tren llega a las diez."]),
    (28, "WRITING", 20, "Messages with a friend",
     ["te extraño - I miss you", "pronto - soon", "volver - to come back, to return"],
     ["Te extraño mucho.", "Vuelvo pronto a Granada."]),
    (26, "FLASHCARDS", 15, "Weather words",
     ["lluvia - rain", "cielo - sky"],
     ["No me gusta la lluvia.", "Hoy el cielo está gris."]),
    (23, "CLASS", 30, "Class: talking about yesterday",
     ["ayer - yesterday", "comprar - to buy", "comer - to eat", "mercado - market"],
     ["Ayer compré fruta en el mercado.", "Comimos en casa de Marta."]),
    (21, "READING", 20, "A recipe for tortilla",
     ["cocinar - to cook", "huevo - egg", "cebolla - onion", "aceite - oil"],
     ["Esta noche cocino yo.", "La tortilla lleva huevos, patatas y cebolla.",
      "Falta un huevo y un poco de aceite."]),
    (18, "SPEAKING", 25, "Daily check: my weekend",
     ["descansar - to rest", "fin de semana - weekend", "amigo - friend"],
     ["El fin de semana descansé mucho.", "Quedé con un amigo para cenar."]),
    (16, "LISTENING", 20, "A song I keep hearing",
     ["soñar - to dream", "corazón - heart", "olvidar - to forget"],
     ["Nunca olvido una canción.", "Anoche soñé con el mar.", "Canta con el corazón."]),
    (13, "CLASS", 30, "Class: making plans",
     ["mañana - tomorrow", "poder - to be able to, can", "quizás - maybe", "reunión - meeting"],
     ["Mañana no puedo, tengo una reunión.", "Quizás podamos vernos el jueves."]),
    (10, "WATCHING", 25, "A film about a lighthouse",
     ["faro - lighthouse", "mar - sea", "tener miedo - to be afraid"],
     ["El faro está junto al mar.", "El niño tiene miedo de la noche.", "Es normal tener miedo."]),
    (7, "READING", 20, "Adverts for flats to rent",
     ["alquilar - to rent", "piso - flat, apartment", "barrio - neighbourhood", "barato - cheap"],
     ["Quiero alquilar un piso en este barrio.", "El piso es tranquilo y barato."]),
    (5, "SPEAKING", 20, "Daily check: at the doctor",
     ["médico - doctor", "cabeza - head", "necesitar - to need"],
     ["El médico me miró la cabeza.", "Necesito descansar un poco."]),
    (4, "WRITING", 20, "An email to a landlord",
     ["visitar - to visit", "disponible - available"],
     ["¿El piso está disponible en marzo?", "Me gustaría visitar el piso el lunes."]),
    (3, "LISTENING", 15, "A podcast about work",
     ["jefe - boss", "empezar - to start", "equipo - team"],
     ["Empiezo un trabajo nuevo el lunes.", "Mi jefe es muy amable.", "Mi equipo trabaja mucho."]),
    (2, "CLASS", 30, "Class: giving opinions",
     ["creer - to think, to believe", "tener razón - to be right", "opinión - opinion"],
     ["Creo que tienes razón.", "A veces cambio de opinión.", "Me gusta tener razón."]),
    (1, "SPEAKING", 20, "Daily check: dinner with friends",
     ["cenar - to have dinner", "contar - to tell, to count", "historia - story"],
     ["Anoche cené con unos amigos.", "Marta contó una historia muy divertida."]),
]
WARMUP_DAYS = {38, 33, 31, 28, 26, 23, 21, 18, 16, 13, 10, 5, 4, 3, 2, 1}
QUIZ_DAYS = {36, 28, 21, 16, 10, 7, 3, 1}
# Four wins by the end, and far enough from the next battle that no visitor reaches it.
BOSS_DAYS = {31, 21, 5, 1}

# Columns that default to the real time when a row is saved.
_STAMPS = [("users", "created_at"), ("study_sessions", "created_at"), ("assessments", "created_at"),
           ("concept_evidence", "created_at"), ("boss_attempts", "started_at"), ("boss_passes", "passed_at"),
           ("bank_forms", "first_seen_at"), ("user_settings", "updated_at"), ("lexemes", "created_at")]


class _SavedWords:
    """Stands in for the online sources: only what demo_words.json holds, which the cache is filled with."""

    enabled = True

    def wiktionary(self, word):
        return None

    def tatoeba(self, word):
        return []

    def translate(self, phrase):
        return None


class _Praise:
    """Grades the sample learner's own sentences, which are known to be right."""

    def chat_json(self, system, user, schema, *, max_tokens=512):
        tokens = schema["properties"]["evidence"]["items"]["properties"]["concept_token"]["enum"]
        return json.dumps({"feedback": f"“{tokens[0]}” is used correctly here.", "evidence": [
            {"concept_token": t, "outcome": "HIT", "issue": "none"} for t in tokens]}, ensure_ascii=False)


class _NoHints:
    def check(self, text):
        return {"status": "unavailable", "reason": "not used in the demo"}


def _backdate(conn: sqlite3.Connection, at: datetime) -> None:
    """Rows are added oldest first, so anything later than ``at`` has just been added."""
    stamp = db.utc_timestamp(at)
    with conn:
        for table, column in _STAMPS:
            conn.execute(f"UPDATE {table} SET {column} = ? WHERE {column} > ?", (stamp, stamp))


def _wrong(item: sqlite3.Row, key: dict, rng: random.Random) -> str:
    payload = json.loads(item["payload_json"])
    if payload["input"] == "choice":
        return rng.choice([o for o in payload["options"] if o not in key["accept"]])
    if payload["input"] == "order":
        return " ".join(reversed(key["accept"][0].split()))
    return "no sé"


def _own_sentence(conn: sqlite3.Connection, verbs: VerbData, user_id: int, entry_id: int) -> str:
    entry = next(e for e in compose.load_entries(conn, verbs, user_id) if e.id == entry_id)
    return next(x.es for x in entry.examples if x.source == "LEARNER")


def _take(conn, verbs, user_id: int, quiz_id: int, at: datetime, tz, rng: random.Random, correct: float) -> None:
    """Answer a quiz the way the sample learner would."""
    items = conn.execute("SELECT * FROM assessment_items WHERE assessment_id = ? ORDER BY id", (quiz_id,)).fetchall()
    for item in items:
        key = json.loads(item["answer_json"])
        if item["item_type"] == "WRITE":
            text = _own_sentence(conn, verbs, user_id, item["bank_entry_id"])
        else:
            text = key["accept"][0] if rng.random() < correct else _wrong(item, key, rng)
        answering.answer_item(conn, user_id, quiz_id, item["id"], text, at, grading.fingerprint)
    result = grading.grade_assessment(conn, user_id, quiz_id, _Praise(), _NoHints(), tz, at)
    if not result.graded:
        raise RuntimeError(f"sample quiz not graded: {result.error}")


def _fight(conn, verbs, user_id: int, at: datetime, tz, rng: random.Random) -> None:
    boss.start(conn, verbs, user_id, progression.total_xp(conn, user_id), listening=True, model_ok=True, now=at, rng=rng)
    quiz_id = conn.execute("SELECT MAX(id) FROM assessments").fetchone()[0]
    _take(conn, verbs, user_id, quiz_id, at, tz, rng, correct=1)


def build(path: Path, verbs: VerbData, now: datetime, tz, words: Path = WORDS_PATH) -> None:
    """Write the sample database to ``path``, which must not exist yet."""
    rng = random.Random(11)  # the same history every day, only the dates move
    today = now.astimezone(tz).date()
    enricher = Enricher(path, _SavedWords(), verbs, inline=True)

    def on(days_ago: int, hour: int, minute: int) -> datetime:
        return datetime.combine(today - timedelta(days=days_ago), time(hour, minute), tz)

    with closing(db.connect(path)) as conn:
        conn.execute("PRAGMA synchronous = OFF")  # a half-written file is thrown away anyway
        db.migrate(conn)
        bootstrap_owner(conn)
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        with conn:
            conn.executemany(
                "INSERT INTO lookup_cache (source, key, status, body_json, fetched_at) VALUES (?, ?, 'ok', ?, ?)",
                [(w["source"], w["key"], json.dumps(w["body"], ensure_ascii=False), db.utc_timestamp(now))
                 for w in json.loads(words.read_text())["lookups"]])
        user_settings.save(conn, user_id, user_settings.SettingsPatch(quiz_items=QUIZ_LENGTH, warmup_items=QUIZ_LENGTH))
        _backdate(conn, on(SESSIONS[0][0], 17, 55))
        for days_ago, activity, minutes, where, terms, sentences in SESSIONS:
            at = on(days_ago, 18, rng.randrange(10, 50))
            study.create(conn, verbs, user_id, StudySessionIn(
                mode="SELF_STUDY", activity_type=activity, duration_minutes=minutes, context_text=where,
                terms=terms, sentences=sentences), at, tz)
            _backdate(conn, at)
            enricher.kick()
            for days, kind, hour in ((WARMUP_DAYS, "WARMUP", 19), (QUIZ_DAYS, "QUICK", 20)):
                if days_ago in days:
                    at = on(days_ago, hour, rng.randrange(5, 50))
                    quiz_id = compose.compose(conn, verbs, user_id, kind=kind, model_ok=False, n=5, rng=rng, now=at)
                    _take(conn, verbs, user_id, quiz_id, at, tz, rng, CORRECT)
                    _backdate(conn, at)
            if days_ago in BOSS_DAYS:
                at = on(days_ago, 21, 10)
                _fight(conn, verbs, user_id, at, tz, rng)
                _backdate(conn, at)
        with conn:  # the phrases, which only have the learner's own meaning
            conn.execute("UPDATE bank_entries SET translation_status = 'offline' WHERE translation_status != 'ok'")
