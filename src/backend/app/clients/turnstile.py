"""Cloudflare Turnstile, which tells people from bots before a demo visit starts (app/demo.py)."""

import logging

import httpx

log = logging.getLogger(__name__)

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
MAX_TOKEN = 2048  # the longest Cloudflare makes
# Cloudflare's way of saying that the visitor's check failed. Anything else is a problem on our side.
VISITOR_ERRORS = {"missing-input-response", "invalid-input-response", "timeout-or-duplicate"}


class TurnstileUnavailable(Exception):
    pass


class Turnstile:
    def __init__(self, secret: str, timeout: float = 5.0, *, transport: httpx.BaseTransport | None = None):
        self._secret = secret
        self._http = httpx.Client(transport=transport, timeout=timeout)

    def passed(self, token: str) -> bool:
        """Whether the visitor passed. A token works once. Raises TurnstileUnavailable when nobody can tell."""
        if not token:
            return False
        try:
            # The visitor's address is optional, so it isn't sent.
            reply = self._http.post(VERIFY_URL, json={"secret": self._secret, "response": token}).json()
            if reply["success"] is True:
                return True
            errors = set(reply.get("error-codes", []))
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise TurnstileUnavailable from exc
        if errors & VISITOR_ERRORS:
            return False
        log.error("Turnstile refused the check itself: %s", ", ".join(sorted(map(str, errors))) or "no reason given")
        raise TurnstileUnavailable
