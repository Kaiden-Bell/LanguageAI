import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[3]

@dataclass(frozen=True)
class Settings:
    data_dir: Path
    frontend_dist: Path
    # Set LANGUAGEAI_SECURE_COOKIES=1 when served over HTTPS (MVP_DESIGN.md §10).
    secure_cookies: bool = False
    session_ttl_hours: int = 24 * 7
    # IANA name. Decides where a "day" ends for streaks and daily XP caps; set it once at setup.
    # Each award stores its local date, so changing this later never rewrites past XP.
    timezone: str = "UTC"
    # Sidecar services (MVP_DESIGN.md §5). An empty URL means "not configured" and counts as down.
    languagetool_url: str = ""
    ollama_url: str = ""
    model_name: str = "qwen2.5:7b"
    languagetool_timeout: float = 3.0
    # Generous because the target homelab has no GPU; a single graded answer takes several seconds.
    model_timeout: float = 120.0
    # Speech sidecar (src/speech): transcription, speech timing and pronunciation scoring. Optional;
    # without it there are no speaking questions. A few seconds per recording on CPU.
    speech_url: str = ""
    speech_timeout: float = 30.0
    # Word data (docs/ROADMAP.md Phase 1). The verb tables are generated at build time
    # (scripts/build_verb_data.py). Online lookups send only the looked-up Spanish word or phrase to
    # Wiktionary, Tatoeba and MyMemory; off by default here so tests never touch the network, on by
    # default in from_env().
    verb_data_path: Path = Path(__file__).resolve().parents[1] / "data" / "verbs.db"
    online_lookups: bool = False
    lookup_timeout: float = 4.0
    lookup_contact: str = ""  # URL or email for the User-Agent of online lookups (Wikimedia policy)
    # Grade model-checked quizzes on a background worker so the learner can keep using the app.
    # Off by default here so tests grade synchronously, on by default in from_env().
    background_grading: bool = False
    # Public demo (demo.py): a private copy of sample data for every visitor, graded by Claude.
    demo: bool = False
    demo_daily_usd: float = 0.50
    demo_monthly_usd: float = 4.00
    # Where the spending is counted. It has to outlive the server, unlike the visits.
    demo_spending_path: Path | None = None
    # The header in which the host's proxy puts the visitor's address, such as Fly-Client-IP. Only set it
    # behind a proxy that overwrites it: anyone else could write what they like there.
    demo_address_header: str = ""
    # Cloudflare Turnstile, which keeps bots from starting visits. Without it anything can start one.
    demo_turnstile_site_key: str = ""
    demo_turnstile_secret: str = field(default="", repr=False)
    demo_waitlist_url: str = ""  # a form for people who want a hosted version. Empty hides the link.
    anthropic_api_key: str = field(default="", repr=False)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def db_path(self) -> Path:
        # The demo copies its database to every visitor, so it must never be a real one.
        return self.data_dir / ("demo-template.db" if self.demo else "languageai.db")

    @property
    def demo_counts_path(self) -> Path:
        return self.demo_spending_path or self.data_dir / "demo-spending.db"

    @classmethod
    def from_env(cls) -> "Settings":
        timezone = os.environ.get("LANGUAGEAI_TIMEZONE") or "UTC"
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"LANGUAGEAI_TIMEZONE={timezone!r} is not a valid IANA timezone (e.g. 'America/Chicago')")
        return cls(
            timezone=timezone,
            data_dir=Path(os.environ.get("LANGUAGEAI_DATA_DIR", REPO_ROOT / "data")),
            frontend_dist=Path(
                os.environ.get(
                    "LANGUAGEAI_FRONTEND_DIST",
                    REPO_ROOT / "src/frontend/spanish-ranked/dist",
                )
            ),
            secure_cookies=os.environ.get("LANGUAGEAI_SECURE_COOKIES", "") in ("1", "true"),
            session_ttl_hours=int(os.environ.get("LANGUAGEAI_SESSION_TTL_HOURS", 24 * 7)),
            languagetool_url=os.environ.get("LANGUAGEAI_LANGUAGETOOL_URL", ""),
            ollama_url=os.environ.get("LANGUAGEAI_OLLAMA_URL", ""),
            model_name=os.environ.get("LANGUAGEAI_MODEL") or "qwen2.5:7b",
            languagetool_timeout=float(os.environ.get("LANGUAGEAI_LANGUAGETOOL_TIMEOUT", 3.0)),
            model_timeout=float(os.environ.get("LANGUAGEAI_MODEL_TIMEOUT", 120.0)),
            speech_url=os.environ.get("LANGUAGEAI_SPEECH_URL", ""),
            speech_timeout=float(os.environ.get("LANGUAGEAI_SPEECH_TIMEOUT", 30.0)),
            verb_data_path=Path(os.environ.get("LANGUAGEAI_VERB_DATA") or cls.verb_data_path),
            online_lookups=os.environ.get("LANGUAGEAI_ONLINE_LOOKUPS", "1") not in ("0", "false", ""),
            lookup_timeout=float(os.environ.get("LANGUAGEAI_LOOKUP_TIMEOUT", 4.0)),
            lookup_contact=os.environ.get("LANGUAGEAI_LOOKUP_CONTACT", ""),
            background_grading=os.environ.get("LANGUAGEAI_BACKGROUND_GRADING", "1") not in ("0", "false", ""),
            demo=os.environ.get("LANGUAGEAI_DEMO", "") in ("1", "true"),
            demo_daily_usd=float(os.environ.get("LANGUAGEAI_DEMO_DAILY_USD") or cls.demo_daily_usd),
            demo_monthly_usd=float(os.environ.get("LANGUAGEAI_DEMO_MONTHLY_USD") or cls.demo_monthly_usd),
            demo_spending_path=Path(p) if (p := os.environ.get("LANGUAGEAI_DEMO_SPENDING_PATH")) else None,
            demo_address_header=os.environ.get("LANGUAGEAI_DEMO_ADDRESS_HEADER", ""),
            demo_turnstile_site_key=os.environ.get("LANGUAGEAI_DEMO_TURNSTILE_SITE_KEY", ""),
            demo_turnstile_secret=os.environ.get("LANGUAGEAI_DEMO_TURNSTILE_SECRET", ""),
            demo_waitlist_url=os.environ.get("LANGUAGEAI_DEMO_WAITLIST_URL", ""),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        )
