import sqlite3
from contextlib import asynccontextmanager, closing
from dataclasses import replace

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db, progression
from .assessment.worker import Grader
from .clients.grammar import GrammarChecker, LanguageToolClient
from .clients.model import LanguageModel, OllamaClient
from .clients.speech import SpeechClient, SpeechService
from .config import Settings
from .lexicon import bank
from .lexicon.enrich import Enricher, reset_offline
from .lexicon.sources import LexiconSources
from .lexicon.verbs import VerbData
from .owner import announce_bootstrap, bootstrap_owner
from .routes.api_keys import router as api_keys_router
from .routes.assessments import router as assessments_router
from .routes.auth import router as auth_router
from .routes.bank import router as bank_router
from .routes.boss import router as boss_router
from .routes.progress import router as progress_router
from .routes.sessions import router as sessions_router
from .routes.settings import router as settings_router
from .routes.system import router as system_router
from .routes.today import router as today_router
from .routes.v1 import router as v1_router


def create_app(
    settings: Settings | None = None,
    *,
    model: LanguageModel | None = None,
    grammar: GrammarChecker | None = None,
    sources: LexiconSources | None = None,
    speech: SpeechService | None = None,
    enrich_inline: bool = False,
) -> FastAPI:
    """``model``, ``grammar``, ``sources`` and ``speech`` default to the configured HTTP clients; tests pass fakes.
    ``enrich_inline`` runs word lookups synchronously instead of on the background worker."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with closing(db.connect(settings.db_path)) as conn:
            db.migrate(conn)
            bootstrap_password = bootstrap_owner(conn)
            # Sessions saved before XP existed (or by an interrupted run) get their awards here.
            progression.award_missing_sessions(conn, settings.tz)
            if conn.execute("SELECT 1 FROM pending_jobs WHERE name = 'reparse_word_bank'").fetchone():
                bank.reparse_all(conn, app.state.verbs)
                with conn:
                    conn.execute("DELETE FROM pending_jobs WHERE name = 'reparse_word_bank'")
            # Without the verb tables nothing could be moved, so the job waits for them.
            if app.state.verbs.available and conn.execute(
                    "SELECT 1 FROM pending_jobs WHERE name = 'regroup_forms'").fetchone():
                bank.regroup_forms(conn, app.state.verbs)
                with conn:
                    conn.execute("DELETE FROM pending_jobs WHERE name = 'regroup_forms'")
            # Terms logged before the word bank existed (or while it failed) are added now.
            bank.ingest_missing(conn, app.state.verbs)
            if app.state.sources.enabled:
                reset_offline(conn)
        if settings.demo:
            # The workers only know one database. The demo grades inside the request and looks nothing up,
            # which one pass over the template records.
            app.state.enricher.run_pending()
            async with demo.running(app.state.visits):
                yield
            return
        if bootstrap_password:
            announce_bootstrap(bootstrap_password)
        app.state.enricher.start()
        app.state.enricher.kick()
        app.state.grader.start()  # also resumes quizzes queued before a restart
        yield
        app.state.grader.stop()
        app.state.enricher.stop()

    if settings.demo:
        from . import demo  # needs requirements-demo.txt

        settings = replace(settings, online_lookups=False, background_grading=False)
        app = FastAPI(title="Language AI", version=__version__, lifespan=lifespan, openapi_url=None)
        demo.install(app, settings)
        model = model or demo.claude(settings)
    else:
        app = FastAPI(title="Language AI", version=__version__, lifespan=lifespan)
        app.state.visits = None
    app.state.settings = settings
    app.state.model = model or OllamaClient(settings.ollama_url, settings.model_name, settings.model_timeout)
    app.state.grammar = grammar or LanguageToolClient(settings.languagetool_url, settings.languagetool_timeout)
    app.state.speech = speech or SpeechClient(settings.speech_url, settings.speech_timeout)
    app.state.verbs = VerbData(settings.verb_data_path)
    app.state.sources = sources or LexiconSources(
        settings.online_lookups, settings.lookup_timeout, contact=settings.lookup_contact
    )
    app.state.enricher = Enricher(settings.db_path, app.state.sources, app.state.verbs, inline=enrich_inline)
    app.state.grader = Grader(settings.db_path, app.state.model, app.state.grammar, settings.tz,
                              inline=not settings.background_grading)

    for router in (auth_router, sessions_router, progress_router, assessments_router, system_router, bank_router,
                   today_router, boss_router, settings_router, api_keys_router, v1_router):
        app.include_router(demo.only_listed(router) if settings.demo else router)

    @app.get("/api/health")
    def health():
        try:
            with closing(db.connect(settings.db_path)) as conn:
                return {"status": "ok", "version": __version__, "schema_version": db.schema_version(conn)}
        except sqlite3.Error:
            return JSONResponse({"status": "error"}, status_code=503)

    # Mounted last so it never shadows /api routes.
    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")

    return app

app = create_app()
