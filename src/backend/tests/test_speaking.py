"""Speaking: read-aloud questions scored from the speech sidecar's analysis (practice/speaking.py)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.speech import BadRecording, SpeechClient, SpeechUnavailable
from app.main import create_app
from app.practice import speaking
from app.practice.check import normalize

from conftest import BOOTSTRAP_PASSWORD, NEW_PASSWORD, set_owner_password, sign_in
from test_assessments import FakeGrammar, FakeModel, log_study

AUDIO = {"audio": ("answer.webm", b"fake-opus-bytes", "audio/webm")}


def analysis(text: str, prob: float = 0.95, *, transcript: str | None = None, omitted=(), weak=None,
             issues=(), no_speech=False) -> dict:
    """What the sidecar returns for a reading of `text`: every word at `prob` unless listed in `weak`
    ({word: prob}); words in `omitted` were left out."""
    weak = weak or {}
    words = []
    for w in normalize(text).split():
        p = 0.05 if w in omitted else weak.get(w, prob)
        words.append({"text": w, "prob": p, "score": p, "omitted": w in omitted,
                      "phones": [{"ipa": "r", "prob": p, "score": p}, {"ipa": "a", "prob": 0.99, "score": 0.99}]})
    said = transcript if transcript is not None else " ".join(w for w in normalize(text).split() if w not in omitted)
    return {
        "duration_ms": 2400,
        "transcript": "" if no_speech else said,
        "words": [],
        "segments": [[0.4, 2.1]],
        "no_speech": no_speech,
        "timing": {"onset_ms": 400, "speech_ms": 1700, "span_ms": 1700, "pause_count": 0, "longest_pause_ms": 0,
                   "words_per_min": 105.9},
        "pronunciation": None if no_speech else {"prob": min([w["prob"] for w in words] or [0]), "fluency": 0.9,
                                                  "completeness": 1.0, "scores": {}, "issues": list(issues),
                                                  "warnings": [], "words": words},
    }


class FakeSpeech:
    """Reads each expected sentence back with `prob`; `next` scripts one response or exception."""

    def __init__(self):
        self.state = "ok"
        self.prob = 0.95
        self.next = None
        self.calls: list[tuple[bytes, str, str | None]] = []

    def analyze(self, audio, mime, text):
        self.calls.append((audio, mime, text))
        scripted, self.next = self.next, None
        if isinstance(scripted, Exception):
            raise scripted
        return scripted(text) if callable(scripted) else scripted or analysis(text, self.prob)

    def status(self):
        return self.state


@pytest.fixture
def speech():
    return FakeSpeech()


@pytest.fixture
def api(settings, speech):
    with TestClient(create_app(settings, model=FakeModel(), grammar=FakeGrammar(), speech=speech)) as c:
        set_owner_password(settings, BOOTSTRAP_PASSWORD)
        sign_in(c, BOOTSTRAP_PASSWORD)
        c.post("/api/auth/change-password", json={"current_password": BOOTSTRAP_PASSWORD, "new_password": NEW_PASSWORD})
        log_study(c)
        yield c


def speaking_on(api):
    assert api.patch("/api/settings", json={"speaking": True}).status_code == 200


def speaking_quiz(api):
    speaking_on(api)
    r = api.post("/api/assessments", json={"focus": "SPEAKING"})
    assert r.status_code == 201, r.text
    return r.json()


def record(api, quiz, item):
    return api.post(f"/api/assessments/{quiz['id']}/items/{item['id']}/audio", files=AUDIO)


# ---------------------------------------------------------------- scoring rules


TARGETS = ["viajar"]
SENTENCE = "Puedo viajar mañana."


def scored(a):
    return speaking.score_read_aloud(SENTENCE, "viajar", TARGETS, a)


def test_a_clear_complete_reading_is_a_hit():
    out = scored(analysis(SENTENCE, 0.95))
    assert out["evidence"] == [{"concept_token": "viajar", "outcome": "HIT", "issue": "none"}]
    assert out["feedback"].startswith("Good") and out["answer"] == SENTENCE
    assert out["speech"]["accuracy"] == 1.0 and out["speech"]["targets"] == ["viajar"]
    assert out["speech"]["timing"]["onset_ms"] == 400


def test_a_shaky_target_word_is_partial_and_names_the_sound():
    out = scored(analysis(SENTENCE, 0.95, weak={"viajar": 0.6}))
    assert out["evidence"][0]["outcome"] == "PARTIAL" and out["evidence"][0]["issue"] == "pronunciation"
    assert "the rolled rr in “viajar”" in out["feedback"]


def test_the_target_word_decides_not_the_others():
    out = scored(analysis(SENTENCE, 0.95, weak={"mañana": 0.3}))
    assert out["evidence"][0]["outcome"] == "HIT"
    assert "Watch" in out["feedback"] and "mañana" in out["feedback"]


def test_skipping_the_target_word_is_a_miss():
    out = scored(analysis(SENTENCE, 0.95, omitted={"viajar"}))
    assert out["evidence"][0] == {"concept_token": "viajar", "outcome": "MISS", "issue": "skipped"}
    assert "You skipped “viajar”" in out["feedback"]


def test_a_different_sentence_is_a_miss_and_says_what_was_heard():
    out = scored(analysis(SENTENCE, 0.1, transcript="me gusta la casa"))
    assert out["evidence"][0]["outcome"] == "MISS" and out["evidence"][0]["issue"] == "words"
    assert "We heard “me gusta la casa”, which is not the sentence" in out["feedback"]
    assert "Work on" not in out["feedback"]  # no sound coaching when the words were different


def test_whisper_mishearing_one_word_still_allows_a_hit():
    out = speaking.score_read_aloud("Necesito la maleta para viajar.", "viajar", TARGETS,
                                    analysis("Necesito la maleta para viajar.", 0.95,
                                             transcript="Necesito la maleta pa viajar"))
    assert out["speech"]["accuracy"] == 0.8 and out["evidence"][0]["outcome"] == "HIT"


def test_recordings_that_cannot_be_scored_ask_for_another_try():
    assert speaking.retry_reason(analysis(SENTENCE, no_speech=True)) == speaking.NO_SPEECH
    assert "too quiet" in speaking.retry_reason(analysis(SENTENCE, issues=["too_quiet"]))
    assert speaking.retry_reason(analysis(SENTENCE, issues=["clipped", "too_noisy"])) is None
    assert speaking.retry_reason(analysis(SENTENCE)) is None


# ---------------------------------------------------------------- composing


def test_speaking_quiz_asks_to_read_real_sentences(api, raw_db):
    quiz = speaking_quiz(api)
    assert quiz["items"] and {i["item_type"] for i in quiz["items"]} == {"READ_ALOUD"}
    item = quiz["items"][0]
    assert item["modality"] == "SPEAKING" and item["payload"]["input"] == "audio"
    assert item["payload"]["text"] in ("Puedo viajar mañana.", "Necesito la maleta.")
    assert item["answer"] is None  # the key stays on the server until answered


def test_speaking_needs_the_setting_and_the_service(api, speech):
    r = api.post("/api/assessments", json={"focus": "SPEAKING"})
    assert r.status_code == 503 and "Settings" in r.json()["detail"]
    speaking_on(api)
    speech.state = "down"
    assert api.post("/api/assessments", json={"focus": "SPEAKING"}).status_code == 503
    for _ in range(5):
        quiz = api.post("/api/assessments", json={"focus": "MIXED"}).json()
        assert "READ_ALOUD" not in {i["item_type"] for i in quiz["items"]}


def test_mixed_quizzes_only_ask_to_speak_when_turned_on(api):
    for _ in range(5):
        quiz = api.post("/api/assessments", json={"focus": "MIXED"}).json()
        assert "READ_ALOUD" not in {i["item_type"] for i in quiz["items"]}


def test_a_browser_that_cannot_record_gets_no_speaking_questions(api):
    speaking_on(api)
    r = api.post("/api/assessments", json={"focus": "SPEAKING", "speaking": False})
    assert r.status_code == 503
    for _ in range(5):
        quiz = api.post("/api/assessments", json={"focus": "MIXED", "speaking": False}).json()
        assert "READ_ALOUD" not in {i["item_type"] for i in quiz["items"]}


# ---------------------------------------------------------------- answering


def test_recorded_answers_are_scored_and_become_speaking_evidence(api, raw_db, speech):
    quiz = speaking_quiz(api)
    body = None
    for item in quiz["items"]:
        r = record(api, quiz, item)
        assert r.status_code == 200, r.text
        body = r.json()
        answered = next(i for i in body["items"] if i["id"] == item["id"])
        assert answered["outcome"] == "HIT" and answered["speech"]["transcript"]
        assert answered["answer"] == item["payload"]["text"]
    assert speech.calls[0][1] == "audio/webm" and speech.calls[0][0] == b"fake-opus-bytes"
    assert speech.calls[0][2] == quiz["items"][0]["payload"]["text"]  # the sidecar scores against the sentence
    assert body["status"] == "GRADED" and body["correct"] == len(quiz["items"])
    modalities = {r[0] for r in raw_db.execute("SELECT modality FROM concept_evidence")}
    assert modalities == {"SPEAKING"}
    attempts = raw_db.execute("SELECT * FROM speech_attempts ORDER BY id").fetchall()
    assert len(attempts) == len(quiz["items"])
    assert attempts[0]["onset_ms"] == 400 and attempts[0]["accuracy"] == 1.0 and attempts[0]["phones_json"] != "[]"
    entry = raw_db.execute("SELECT hits, box FROM bank_entries WHERE id = ?", (quiz["items"][0]["entry_id"],)).fetchone()
    assert entry["hits"] >= 1  # the spaced-review schedule moved


def test_service_down_leaves_the_question_open(api, raw_db, speech):
    quiz = speaking_quiz(api)
    item = quiz["items"][0]
    speech.next = SpeechUnavailable("The speech service could not be reached.")
    r = record(api, quiz, item)
    assert r.status_code == 503 and "could not be reached" in r.json()["detail"]
    assert raw_db.execute("SELECT response_text FROM assessment_items WHERE id = ?", (item["id"],)).fetchone()[0] is None
    assert record(api, quiz, item).status_code == 200  # and it can be tried again


def test_silence_asks_for_another_try(api, raw_db, speech):
    quiz = speaking_quiz(api)
    item = quiz["items"][0]
    speech.next = lambda text: analysis(text, no_speech=True)
    r = record(api, quiz, item)
    assert r.status_code == 422 and r.json()["detail"] == speaking.NO_SPEECH
    speech.next = BadRecording("The recording could not be read.")
    assert record(api, quiz, item).status_code == 422
    assert raw_db.execute("SELECT COUNT(*) FROM speech_attempts").fetchone()[0] == 0
    assert raw_db.execute("SELECT response_text FROM assessment_items WHERE id = ?", (item["id"],)).fetchone()[0] is None


def test_oversized_and_empty_uploads_are_refused(api, speech, monkeypatch):
    from app import routes_assessments

    quiz = speaking_quiz(api)
    item = quiz["items"][0]
    r = api.post(f"/api/assessments/{quiz['id']}/items/{item['id']}/audio",
                 files={"audio": ("a.webm", b"", "audio/webm")})
    assert r.status_code == 422
    monkeypatch.setattr(routes_assessments, "MAX_AUDIO_BYTES", 4)
    assert record(api, quiz, item).status_code == 413
    assert speech.calls == []


def test_speaking_questions_cannot_be_typed(api):
    quiz = speaking_quiz(api)
    item = quiz["items"][0]
    r = api.post(f"/api/assessments/{quiz['id']}/answers", json={"item_id": item["id"], "text": item["payload"]["text"]})
    assert r.status_code == 422
    r = api.post(f"/api/assessments/{quiz['id']}/submit",
                 json={"answers": [{"item_id": i["id"], "text": i["payload"]["text"]} for i in quiz["items"]]})
    assert r.status_code == 422


def test_a_typed_question_cannot_be_recorded(api, raw_db):
    quiz = api.post("/api/assessments", json={"focus": "MIXED"}).json()
    r = record(api, quiz, quiz["items"][0])
    assert r.status_code == 422


def test_skipped_questions_record_nothing(api, raw_db):
    quiz = speaking_quiz(api)
    body = None
    for item in quiz["items"]:
        r = api.post(f"/api/assessments/{quiz['id']}/items/{item['id']}/skip")
        assert r.status_code == 200, r.text
        body = r.json()
    assert body["status"] == "GRADED" and body["correct"] == 0
    assert all(i["skipped"] and i["outcome"] is None for i in body["items"])
    assert raw_db.execute("SELECT COUNT(*) FROM concept_evidence").fetchone()[0] == 0
    assert raw_db.execute("SELECT SUM(hits + partials + misses) FROM bank_entries").fetchone()[0] == 0
    recap = api.get("/api/recap").json()
    assert recap["last_quiz"]["correct"] == 0
    r = api.post(f"/api/assessments/{quiz['id']}/items/{quiz['items'][0]['id']}/skip")
    assert r.status_code == 409


def test_speaking_skill_is_assessed_from_recordings(api, raw_db):
    for _ in range(6):
        quiz = speaking_quiz(api)
        for item in quiz["items"]:
            assert record(api, quiz, item).status_code == 200
    skills = {s["key"]: s for s in api.get("/api/progress/skills").json()["skills"]}
    assert skills["SPEAKING"]["answers"] >= 8 and skills["SPEAKING"]["status"] == "ASSESSED"


def test_status_reports_the_speech_service(api, speech):
    assert api.get("/api/system/status").json()["speech"] == "ok"


# ---------------------------------------------------------------- client


def _client(handler):
    return SpeechClient("http://speech:8020", transport=httpx.MockTransport(handler))


def test_client_posts_the_recording_and_the_sentence():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = request.content
        return httpx.Response(200, json={"transcript": "hola"})

    assert _client(handler).analyze(b"abc", "audio/webm", "Hola.") == {"transcript": "hola"}
    assert seen["url"] == "http://speech:8020/v1/analyze"
    assert b"abc" in seen["body"] and "Hola.".encode() in seen["body"]


def test_client_errors():
    bad = _client(lambda r: httpx.Response(422, json={"detail": "The recording could not be read."}))
    with pytest.raises(BadRecording, match="could not be read"):
        bad.analyze(b"x", "audio/webm", "Hola.")
    with pytest.raises(SpeechUnavailable):
        _client(lambda r: httpx.Response(500)).analyze(b"x", "audio/webm", "Hola.")

    def refuse(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(SpeechUnavailable, match="could not be reached"):
        _client(refuse).analyze(b"x", "audio/webm", "Hola.")
    with pytest.raises(SpeechUnavailable, match="not set up"):
        SpeechClient("").analyze(b"x", "audio/webm", "Hola.")


def test_client_status():
    assert _client(lambda r: httpx.Response(200, json={"status": "ok"})).status() == "ok"
    assert _client(lambda r: httpx.Response(503)).status() == "down"
    assert SpeechClient("").status() == "down"
