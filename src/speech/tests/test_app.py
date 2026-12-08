from fastapi.testclient import TestClient

import app as speech_app
from engine import BadAudio


class FakeEngine:
    def __init__(self):
        self.calls = []

    def analyze(self, audio, text):
        self.calls.append((audio, text))
        if audio == b"bad":
            raise BadAudio("The recording could not be read.")
        return {"transcript": "hola", "no_speech": False}


def client(engine):
    return TestClient(speech_app.create_app(engine))


def test_health():
    with client(FakeEngine()) as c:
        assert c.get("/healthz").json() == {"status": "ok"}


def test_analyze_passes_audio_and_text():
    engine = FakeEngine()
    with client(engine) as c:
        r = c.post("/v1/analyze", files={"audio": ("a.webm", b"abc", "audio/webm")}, data={"text": "Hola."})
    assert r.status_code == 200 and r.json()["transcript"] == "hola"
    assert engine.calls == [(b"abc", "Hola.")]


def test_text_is_optional():
    engine = FakeEngine()
    with client(engine) as c:
        assert c.post("/v1/analyze", files={"audio": ("a.webm", b"abc", "audio/webm")}).status_code == 200
    assert engine.calls == [(b"abc", None)]


def test_bad_audio_is_422():
    with client(FakeEngine()) as c:
        r = c.post("/v1/analyze", files={"audio": ("a.webm", b"bad", "audio/webm")})
    assert r.status_code == 422 and "could not be read" in r.json()["detail"]


def test_too_large_is_413(monkeypatch):
    monkeypatch.setattr(speech_app, "MAX_BYTES", 4)
    with client(FakeEngine()) as c:
        r = c.post("/v1/analyze", files={"audio": ("a.webm", b"12345", "audio/webm")})
    assert r.status_code == 413


def test_only_spanish():
    with client(FakeEngine()) as c:
        r = c.post("/v1/analyze", files={"audio": ("a.webm", b"abc", "audio/webm")}, data={"lang": "fr"})
    assert r.status_code == 422
