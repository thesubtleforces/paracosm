"""What the engine asks of a model, whoever serves it.

A request names a role (referee, narrator, planner...), carries text, and optionally a
JSON schema the answer must fit. A model never receives a tool, a path or a platform id.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from paracosm.llm.costs import Usage

STOP_REASONS = ("end", "refusal", "max_tokens", "content_filter")

_REFUSAL_RE = re.compile(
    r"^\W*(?:i['’]?m sorry|i am sorry|sorry,|i can['’]?t|i cannot|i won['’]?t|i will not|"
    r"i['’]?m not able|i am not able|i['’]?m unable|i am unable|as an ai|"
    r"i must decline|i have to decline)",
    re.IGNORECASE,
)


def looks_like_refusal(text: str) -> bool:
    """True when a model answered a request for structured output with an apology.

    Vendors often deliver a refusal as an ordinary answer. Treating it as a broken answer
    would send the same request to the next model, which is exactly what must not happen.
    """
    return bool(_REFUSAL_RE.match(text.strip()[:200]))


@dataclass(frozen=True)
class SystemBlock:
    """A piece of the system prompt. ``cache`` marks the end of a stable prefix."""

    text: str
    cache: bool = False


@dataclass(frozen=True)
class LLMRequest:
    role: str
    system: tuple[SystemBlock, ...]
    user: str
    schema: Mapping[str, Any] | None = None
    schema_name: str = "reply"
    max_tokens: int = 1024
    effort: str | None = None  # None means "no hidden reasoning" where that can be chosen
    timeout_s: float = 20.0
    budget: str = "free_play"
    meta: Mapping[str, Any] = field(default_factory=dict)  # player, table and turn ids


@dataclass(frozen=True)
class LLMResult:
    text: str
    data: dict[str, Any] | None
    model: str
    usage: Usage
    cost_usd: float
    latency_ms: int
    stop_reason: str = "end"
    request_id: str | None = None
    # True when the call was billed to the owner's own vendor account, not to the
    # aggregator's balance. The ledger shows such spend in its own column.
    own_key: bool = False
    detail: str = ""  # for a refusal, the vendor's category where it gives one
    host: str = ""  # which host answered, where the vendor says
    # The model was told not to reason and this host reasoned all the same. Hidden
    # reasoning comes out of the same allowance as the answer, so it cuts scenes short.
    reasoned_unasked: bool = False

    @property
    def refused(self) -> bool:
        return self.stop_reason in ("refusal", "content_filter")


class LLMError(Exception):
    """A call that failed without an answer.

    ``kind`` says whether trying another model can help: an outage can fall back, a bad
    request cannot.
    """

    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message or kind)
        self.kind = kind  # timeout | server | rate | network | bad_request | auth | bad_output

    @property
    def is_outage(self) -> bool:
        return self.kind in ("timeout", "server", "rate", "network")


class LLM(Protocol):
    name: str

    def complete(self, request: LLMRequest) -> LLMResult: ...


Handler = Callable[[LLMRequest], "dict[str, Any] | str | LLMResult"]


class FakeLLM:
    """A scripted model for tests, the drill and terminal play.

    Each role has a handler that builds an answer from the request. A handler may raise
    ``LLMError`` or return an ``LLMResult`` with a refusal to exercise those paths.
    """

    def __init__(self, handlers: Mapping[str, Handler] | None = None, name: str = "fake") -> None:
        self.name = name
        self.handlers: dict[str, Handler] = dict(handlers or {})
        self.calls: list[LLMRequest] = []

    def on(self, role: str, handler: Handler) -> None:
        self.handlers[role] = handler

    def complete(self, request: LLMRequest) -> LLMResult:
        self.calls.append(request)
        handler = self.handlers.get(request.role) or self.handlers.get("*")
        if handler is None:
            raise LLMError("bad_request", f"fake model has no handler for role {request.role!r}")
        out = handler(request)
        if isinstance(out, LLMResult):
            return out
        usage = Usage(
            tokens_in=max(1, len(request.user) // 4),
            tokens_out=max(1, len(str(out)) // 4),
        )
        if isinstance(out, dict):
            return LLMResult(
                text="", data=out, model=self.name, usage=usage, cost_usd=0.0, latency_ms=1
            )
        return LLMResult(
            text=str(out), data=None, model=self.name, usage=usage, cost_usd=0.0, latency_ms=1
        )
