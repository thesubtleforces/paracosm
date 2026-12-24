"""Which model plays which role, and what happens when one fails.

Two rules are enforced here and nowhere else:

- An outage falls back. A timeout, a server error or an unusable answer moves on to the
  next model in the chain, while the turn's time budget lasts.
- A refusal ends the call. A model that declined is never "retried" on another model:
  the result goes back to the engine, which redirects the scene in voice.

Every call is written to the cost ledger, including the ones that failed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from paracosm.core.deadline import Deadline
from paracosm.events import EventLog
from paracosm.llm.base import LLM, LLMError, LLMRequest, LLMResult
from paracosm.llm.costs import Ledger

MIN_CALL_SECONDS = 2.0
DEFAULT_ESTIMATE_USD = 0.02  # room a budget line must have before a call is made


class NoModelAnswered(LLMError):
    def __init__(self, role: str, last: LLMError | None) -> None:
        super().__init__(last.kind if last else "timeout", f"no model answered for {role}: {last}")
        self.role = role
        self.last = last


class ModelRouter:
    def __init__(
        self,
        models: Mapping[str, LLM],
        routes: Mapping[str, Mapping[str, Sequence[str]]],
        ledger: Ledger,
        events: EventLog | None = None,
    ) -> None:
        self.models = dict(models)
        self.routes = {role: {tier: list(chain) for tier, chain in tiers.items()}
                       for role, tiers in routes.items()}  # fmt: skip
        self.ledger = ledger
        self.events = events
        for role, tiers in self.routes.items():
            for tier, chain in tiers.items():
                missing = [name for name in chain if name not in self.models]
                if missing:
                    raise ValueError(f"route {role}/{tier} names unknown models: {missing}")

    def chain(self, role: str, tier: str = "default") -> list[str]:
        tiers = self.routes.get(role)
        if not tiers:
            raise KeyError(f"no models are routed for role {role!r}")
        return list(tiers.get(tier) or tiers["default"])

    def call(
        self,
        role: str,
        request: LLMRequest,
        *,
        tier: str = "default",
        deadline: Deadline | None = None,
        skip: int = 0,
        take: int = 1,
    ) -> LLMResult:
        """Ask the role's model, falling back along the chain on an outage.

        ``skip`` starts further down the chain, for when the first model answered but its
        answer failed the engine's own checks. ``take`` is above one when the same
        question is put to the same model again in one turn on purpose (a second reading):
        each take is booked, where a turn played over again is booked once.
        """
        meta = request.meta
        last: LLMError | None = None
        chain = self.chain(role, tier)
        attempt = skip
        again: set[str] = set()  # models asked a second time, on another host
        while attempt < len(chain):
            name = chain[attempt]
            timeout = request.timeout_s
            if deadline is not None:
                timeout = deadline.allow(request.timeout_s)
                if timeout < MIN_CALL_SECONDS:
                    break
            self.ledger.check(
                request.budget, about_to_spend=DEFAULT_ESTIMATE_USD,
                finishing=bool(meta.get("finishing")),
            )  # fmt: skip
            turn_id = meta.get("turn_id")
            mark = "again" if name in again else ""
            idem = f"{turn_id}:{role}:{attempt}{mark}" if turn_id else None
            if idem and take > 1:
                idem += f":take{take}"
            try:
                result = self.models[name].complete(replace(request, timeout_s=timeout))
            except LLMError as exc:
                last = exc
                self._record(request, name, role, None, idem, note=exc.kind)
                if exc.is_outage or exc.kind == "bad_output":
                    self._event("turn.fallback", meta, model=name, role=role, why=exc.kind)
                    attempt += 1
                    continue
                raise
            self._record(request, name, role, result, idem)
            if result.reasoned_unasked:
                # Told not to reason, and its host did: the adapter keeps away from that
                # host from here on, and the maker is shown that it happened.
                self._event(
                    "model.reasoned", meta, model=name, role=role, host=result.host,
                    tokens=result.usage.tokens_reasoning,
                )  # fmt: skip
            if result.refused:
                return result
            if request.schema is not None and result.data is None:
                last = LLMError("bad_output", f"{name}: stopped on {result.stop_reason}")
                self._event("turn.fallback", meta, model=name, role=role, why=result.stop_reason)
                if result.reasoned_unasked and name not in again:
                    # The reasoning ate the answer. The same model, once more, on a host
                    # that does as it is told, before a dearer one is asked.
                    again.add(name)
                    continue
                attempt += 1
                continue
            return result
        raise NoModelAnswered(role, last)

    def _record(
        self,
        request: LLMRequest,
        name: str,
        role: str,
        result: LLMResult | None,
        idem: str | None,
        note: str | None = None,
    ) -> None:
        meta = request.meta
        crossed = self.ledger.record(
            budget=request.budget,
            kind="llm",
            cost_usd=result.cost_usd if result else 0.0,
            player_id=meta.get("player_id"),
            table_id=meta.get("table_id"),
            turn_id=meta.get("turn_id"),
            role=role,
            model=result.model if result else name,
            usage=result.usage if result else None,
            latency_ms=result.latency_ms if result else None,
            ok=result is not None,
            bundled=bool(result and result.own_key),
            note=note,
            idem=idem,
        )
        for threshold in crossed:
            self._event("budget.threshold", meta, budget=request.budget, threshold=threshold)

    def _event(self, name: str, meta: Mapping[str, Any], **props: Any) -> None:
        if self.events is None:
            return
        player = meta.get("player_id")
        table = meta.get("table_id")
        self.events.log(
            name,
            player_id=player if isinstance(player, str) else None,
            table_id=table if isinstance(table, str) else None,
            **props,
        )
