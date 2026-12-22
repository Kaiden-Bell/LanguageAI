"""Speech sidecar client (src/speech).

Optional: without it there are no speaking questions. A recording that can't be analysed leaves its
question unanswered, so the learner can try again.
"""

from typing import Protocol

import httpx


class SpeechUnavailable(Exception):
    """Messages reach the learner."""


class BadRecording(Exception):
    """The recording is at fault, not the service, so recording again can help. Messages reach the learner."""


class SpeechService(Protocol):
    def analyze(self, audio: bytes, mime: str, text: str | None) -> dict:
        """Raises SpeechUnavailable or BadRecording. Result shape: src/speech/engine.py."""
        ...

    def status(self) -> str:
        """'ok' or 'down'."""
        ...


class SpeechClient:
    def __init__(self, url: str, timeout: float = 30.0, *, transport: httpx.BaseTransport | None = None):
        self._url = url.rstrip("/")
        self._http = httpx.Client(transport=transport, timeout=timeout)

    def analyze(self, audio: bytes, mime: str, text: str | None) -> dict:
        if not self._url:
            raise SpeechUnavailable("Speaking practice is not set up on this server.")
        try:
            response = self._http.post(
                f"{self._url}/v1/analyze",
                files={"audio": ("recording", audio, mime or "application/octet-stream")},
                data={"text": text or "", "lang": "es"},
            )
            if response.status_code in (413, 422):
                raise BadRecording(response.json().get("detail") or "The recording could not be used.")
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            raise SpeechUnavailable("The speech service took too long to answer.") from exc
        except httpx.ConnectError as exc:
            raise SpeechUnavailable("The speech service could not be reached.") from exc
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise SpeechUnavailable("The speech service returned an error.") from exc

    def status(self) -> str:
        if not self._url:
            return "down"
        try:
            self._http.get(f"{self._url}/healthz", timeout=3.0).raise_for_status()
        except httpx.HTTPError:
            return "down"
        return "ok"
