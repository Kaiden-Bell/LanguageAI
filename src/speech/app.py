"""Speech sidecar for LanguageAI: transcription, speech timing and pronunciation scoring.

Internal network only, like LanguageTool: there is no authentication, and the app is the only
client. Audio is analysed in memory and never written to disk.
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from engine import BadAudio, Engine

MAX_BYTES = int(os.environ.get("SPEECH_MAX_BYTES") or 2 * 1024 * 1024)


def create_app(engine=None) -> FastAPI:
    """Tests pass a fake engine; otherwise the models load at startup (this takes a few seconds)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.engine is None:
            app.state.engine = Engine()
        yield

    app = FastAPI(title="LanguageAI speech", lifespan=lifespan)
    app.state.engine = engine

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.post("/v1/analyze")
    def analyze(
        audio: UploadFile = File(...),
        text: str | None = Form(None, max_length=500),
        lang: str = Form("es"),
    ):
        if lang != "es":
            raise HTTPException(422, "Only Spanish (es) is supported.")
        data = audio.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "The recording is too large.")
        try:
            return app.state.engine.analyze(data, text or None)
        except BadAudio as exc:
            raise HTTPException(422, str(exc))

    return app


app = create_app()
