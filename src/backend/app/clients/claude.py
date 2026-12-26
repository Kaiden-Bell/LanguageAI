"""Claude, for the public demo (app/demo.py). Self-hosted installs grade with Ollama (clients/model.py).

Every call reserves its worst-case cost first, so the demo can't spend more than its budget even when
many answers are graded at once.
"""

import math
import threading
import time
from typing import Protocol

import anthropic

from .model import ModelUnavailable

MODEL = "claude-haiku-5-5"
# Millionths of a dollar per token, for prompts under 100,000 tokens.
INPUT_PRICE, OUTPUT_PRICE = 0.10, 0.50
THINKING_ROOM = 2048  # thinking counts toward max_tokens, on top of the answer the caller sized
OVERHEAD_TOKENS = 1000  # what the API adds around the prompt, mostly for the JSON schema
MAX_AT_ONCE = 16  # grading runs inside requests, and must leave threads for everyone else
QUEUE_SECONDS = 10.0
# A bad key or a reached spending limit fails every call, so stop offering sentences for a while.
REFUSED_SECONDS = 300.0

BUSY = "Too many answers are being graded right now. Try again in a moment."


class BudgetSpent(ModelUnavailable):
    pass


class Budget(Protocol):
    """Amounts are millionths of a dollar."""

    def reserve(self, amount: int) -> object:
        """Set the amount aside and return a ticket for settle(). Raises BudgetSpent."""
        ...

    def settle(self, ticket: object, actual: int) -> None: ...

    def has_room(self) -> bool: ...


def cost(input_tokens: int, output_tokens: int) -> int:
    return math.ceil(input_tokens * INPUT_PRICE + output_tokens * OUTPUT_PRICE)


class ClaudeClient:
    def __init__(self, api_key: str | None, budget: Budget, timeout: float = 30.0, *, http_client=None):
        """``api_key`` None leaves finding credentials to the library (used by the grading test)."""
        self._budget = budget
        self._configured = api_key != ""
        # No automatic retries: each one could be billed without having been reserved.
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=0,
                                           http_client=http_client) if self._configured else None
        self._slots = threading.BoundedSemaphore(MAX_AT_ONCE)
        self._refused_until = 0.0

    def chat_json(self, system: str, user: str, schema: dict, *, max_tokens: int = 512) -> str:
        if self._client is None:
            raise ModelUnavailable("Claude is not set up on this server.")
        schema = anthropic.transform_schema(schema)  # the API rejects some keywords, such as minLength
        max_tokens += THINKING_ROOM
        # A token is at least one byte, so the byte count can only overestimate.
        prompt_bytes = sum(len(str(part).encode()) for part in (system, user, schema))
        if not self._slots.acquire(timeout=QUEUE_SECONDS):
            raise ModelUnavailable(BUSY)
        try:
            ticket = self._budget.reserve(cost(prompt_bytes + OVERHEAD_TOKENS, max_tokens))
            try:
                response = self._client.messages.create(
                    model=MODEL,
                    max_tokens=max_tokens,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                    output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                )
            except anthropic.APIStatusError as exc:
                self._budget.settle(ticket, 0)  # an error reply isn't billed
                raise self._explain(exc) from exc
            # After a timeout or a dropped connection the call may still be billed: the reservation stays.
            except anthropic.APITimeoutError as exc:
                raise ModelUnavailable("Claude took too long to answer.") from exc
            except anthropic.APIError as exc:
                raise ModelUnavailable("Claude could not be reached.") from exc
            usage = response.usage
            self._budget.settle(ticket, cost(usage.input_tokens, usage.output_tokens))
        finally:
            self._slots.release()
        if response.stop_reason == "refusal":
            raise ModelUnavailable("Claude declined to grade this answer.")
        if response.stop_reason != "end_turn":  # cut off, or it didn't match the schema
            raise ModelUnavailable("Claude's answer was incomplete.")
        return next((b.text for b in reversed(response.content) if b.type == "text"), "")

    def _explain(self, exc: anthropic.APIStatusError) -> ModelUnavailable:
        if exc.status_code in (400, 401, 402, 403, 404):
            self._refused_until = time.monotonic() + REFUSED_SECONDS
            return ModelUnavailable("Claude is not available to this server right now.")
        if exc.status_code in (429, 529):
            return ModelUnavailable(BUSY)
        return ModelUnavailable("Claude returned an error.")

    def status(self) -> str:
        """Answered without calling the API, so it costs nothing to ask."""
        if self._client is None or time.monotonic() < self._refused_until or not self._budget.has_room():
            return "down"
        return "ok"
