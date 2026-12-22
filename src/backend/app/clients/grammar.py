"""LanguageTool client (MVP_DESIGN.md §8).

Its findings are only hints for the model, so grading carries on when it is slow or down. "Unavailable"
is a separate result so that "not checked" is never mistaken for "no mistakes found".
"""

import threading
import time
from typing import Callable, Protocol

import httpx

# Style, punctuation and casing rules are noise when grading a beginner. Dropped matches are still
# stored (kept=False) for audit.
KEEP_CATEGORIES = {"TYPOS", "CONFUSIONS", "DIACRITICS", "GRAMMAR"}
KEEP_PREFIXES = ("AGREEMENT_",)

# Without a breaker, every answer would wait out the full timeout while the service is down.
FAILURE_THRESHOLD = 3
COOLDOWN_SECONDS = 60.0


class GrammarChecker(Protocol):
    def check(self, text: str) -> dict: ...

    def status(self) -> str:
        """'ok', 'degraded' or 'down'."""
        ...


def _keep(category: str) -> bool:
    return category in KEEP_CATEGORIES or category.startswith(KEEP_PREFIXES)


def _unavailable(reason: str) -> dict:
    return {"status": "unavailable", "reason": reason}


class LanguageToolClient:
    def __init__(
        self,
        url: str,
        timeout: float = 3.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        transport: httpx.BaseTransport | None = None,
    ):
        self._url = url.rstrip("/")
        self._timeout = timeout
        self._clock = clock
        self._http = httpx.Client(transport=transport, timeout=timeout)
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = 0.0

    @property
    def breaker_open(self) -> bool:
        return self._clock() < self._open_until

    def _record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self._failures = 0
                self._open_until = 0.0
                return
            self._failures += 1
            if self._failures >= FAILURE_THRESHOLD:
                self._open_until = self._clock() + COOLDOWN_SECONDS
                # After the cooldown, a single failure is enough to open it again.
                self._failures = FAILURE_THRESHOLD - 1

    def check(self, text: str) -> dict:
        if not self._url:
            return _unavailable("not configured")
        if self.breaker_open:
            return _unavailable("skipped after repeated failures")
        try:
            response = self._http.post(f"{self._url}/v2/check", data={"language": "es", "text": text})
            response.raise_for_status()
            raw = response.json()["matches"]
            matches = [
                {
                    "rule": m["rule"]["id"],
                    "category": m["rule"]["category"]["id"],
                    "kept": _keep(m["rule"]["category"]["id"]),
                    "message": m["message"],
                    "span": text[m["offset"] : m["offset"] + m["length"]],
                    "suggest": [r["value"] for r in m["replacements"][:3]],
                }
                for m in raw
            ]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self._record(False)
            return _unavailable(type(exc).__name__)
        self._record(True)
        return {"status": "ok", "matches": matches}

    def status(self) -> str:
        if not self._url:
            return "down"
        try:
            self._http.get(f"{self._url}/v2/languages", timeout=min(self._timeout, 2.0)).raise_for_status()
        except httpx.HTTPError:
            return "down"
        return "degraded" if self.breaker_open else "ok"
