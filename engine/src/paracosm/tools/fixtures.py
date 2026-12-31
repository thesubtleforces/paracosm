"""Record real answers from real services, so tests replay facts and not guesses.

``python -m paracosm fixtures models`` makes one small structured call to each candidate
model and saves the raw answer under ``tests/fixtures/``. Each call is charged to the
``bakeoff`` budget line. For every model it also learns two things the engine depends on:
which reasoning setting the model accepts, and whether it can be served under a
no-retention data policy.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paracosm.llm.base import LLMError, LLMRequest, LLMResult, SystemBlock
from paracosm.llm.costs import BudgetExceeded, Ledger
from paracosm.llm.openai_compat import OpenAICompat
from paracosm.paths import ENGINE_ROOT
from paracosm.schema import is_valid

FIXTURES_DIR = ENGINE_ROOT / "tests" / "fixtures"

CANDIDATE_MODELS: tuple[str, ...] = (
    # referee and everyday narrator
    "anthropic/claude-haiku-5.5",
    "deepseek/deepseek-v4.1-flash-1017",
    "moonshotai/kimi-k3.2-flash",  # recorded on 31 Dec 2026
    "z-ai/glm-5.3-flash",
    "openai/gpt-6-luna",
    "qwen/qwen4-35b-a3b",
    "x-ai/grok-4.5",
    # premium narrator
    "moonshotai/kimi-k3.1-pro",
    "anthropic/claude-sonnet-5.5",
    "z-ai/glm-5.4",
    "google/gemini-4-hydrogen",
    "x-ai/grok-4.7",
    "openai/gpt-6.2-sol",
    # top writer
    "anthropic/claude-fable-5.2",
    "anthropic/claude-opus-5.5",
    "openai/gpt-6.3-astra",
)

# Tried in order until the model accepts one. "none" is what a 20-second turn wants.
REASONING_SETTINGS: tuple[dict[str, Any] | None, ...] = (
    {"effort": "none"},
    {"effort": "low", "exclude": True},
    None,
)

PROBE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["narration", "outcome_echo", "choices"],
    "properties": {
        "narration": {"type": "string"},
        "outcome_echo": {"type": "string", "enum": ["success", "failure"]},
        "choices": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", "stat", "difficulty", "advances_goal"],
                "properties": {
                    "label": {"type": "string"},
                    "stat": {
                        "type": "string",
                        "enum": ["might", "agility", "wits", "presence", "spirit"],
                    },
                    "difficulty": {
                        "type": "string",
                        "enum": ["easy", "routine", "hard", "heroic", "legendary"],
                    },
                    "advances_goal": {"type": "boolean"},
                },
            },
        },
    },
}

PROBE_SYSTEM = (
    "You are the narrator of a text adventure. Second person, present tense. "
    "Answer only with JSON that fits the schema you were given."
)
PROBE_USER = (
    "World: a storm-battered lighthouse on a rock, tonight. Goal: relight the lamp before the "
    "supply ship reaches the reef.\n"
    "The keeper forces the storm-jammed lamp-room door. The dice say: success.\n"
    "Write the scene in 60 to 90 words. Then offer exactly three choices, at least one of "
    "which moves toward the goal. Set outcome_echo to the outcome you were given."
)


@dataclass
class ProbeResult:
    model: str
    ok: bool
    reasoning: dict[str, Any] | None = None
    no_retention: bool = False
    result: LLMResult | None = None
    error: str = ""
    attempts: int = 0


def slug(model: str) -> str:
    return model.replace("/", "__").replace(":", "_")


def probe_request(timeout_s: float = 60.0) -> LLMRequest:
    return LLMRequest(
        role="narrator",
        system=(SystemBlock(PROBE_SYSTEM, cache=True),),
        user=PROBE_USER,
        schema=PROBE_SCHEMA,
        schema_name="scene",
        max_tokens=700,
        timeout_s=timeout_s,
        budget="bakeoff",
    )


def probe_model(model: str, ledger: Ledger, *, timeout_s: float = 60.0) -> tuple[ProbeResult, Any]:
    """Find the settings a model accepts and return its raw answer."""
    probe = ProbeResult(model=model, ok=False)
    request = probe_request(timeout_s)
    raw: Any = None
    for no_retention in (True, False):
        for reasoning in REASONING_SETTINGS:
            provider: dict[str, Any] = {"require_parameters": True}
            if no_retention:
                provider["data_collection"] = "deny"
            adapter = OpenAICompat(model, reasoning=reasoning, provider=provider)
            if reasoning is None:
                adapter.reasoning = None
            ledger.check("bakeoff", about_to_spend=0.10)
            probe.attempts += 1
            try:
                result = adapter.complete(request)
            except LLMError as exc:
                probe.error = f"{exc.kind}: {exc}"[:400]
                if exc.kind in ("bad_request", "bad_output"):
                    if exc.kind == "bad_output":
                        raw = adapter.last_raw
                    continue  # try the next reasoning setting
                if exc.kind in ("timeout", "server", "rate", "network"):
                    continue
                return probe, raw
            ledger.record(
                budget="bakeoff",
                kind="llm",
                cost_usd=result.cost_usd,
                role="fixture",
                model=model,
                usage=result.usage,
                latency_ms=result.latency_ms,
                bundled=result.own_key,
                note="fixture probe",
            )
            raw = adapter.last_raw
            if result.stop_reason != "end" or not is_valid(result.data, PROBE_SCHEMA):
                # A real answer, but not a usable one (for example the model spent its
                # whole allowance reasoning). Keep it as a fixture and try the next setting.
                probe.result = result
                probe.reasoning = reasoning
                probe.no_retention = no_retention
                probe.error = f"unusable answer: stopped on {result.stop_reason}"
                continue
            probe.ok = True
            probe.reasoning = reasoning
            probe.no_retention = no_retention
            probe.result = result
            probe.error = ""
            return probe, adapter.last_raw
    return probe, raw


def record_models(
    ledger: Ledger,
    models: Sequence[str] = CANDIDATE_MODELS,
    out_dir: Path | None = None,
    *,
    timeout_s: float = 60.0,
) -> list[ProbeResult]:
    out = (out_dir or FIXTURES_DIR) / "openrouter"
    out.mkdir(parents=True, exist_ok=True)
    results: list[ProbeResult] = []
    for model in models:
        try:
            probe, raw = probe_model(model, ledger, timeout_s=timeout_s)
        except BudgetExceeded as stop:
            print(f"stopped: {stop}")
            break
        results.append(probe)
        record: dict[str, Any] = {
            "model": model,
            "ok": probe.ok,
            "reasoning_setting": probe.reasoning,
            "no_retention_route": probe.no_retention,
            "attempts": probe.attempts,
            "error": probe.error,
            "request": {"schema_name": "scene", "max_tokens": 700},
            "response": raw,
        }
        if probe.result is not None:
            record["measured"] = {
                "latency_ms": probe.result.latency_ms,
                "cost_usd": probe.result.cost_usd,
                "tokens_in": probe.result.usage.tokens_in,
                "tokens_out": probe.result.usage.tokens_out,
                "tokens_cached": probe.result.usage.tokens_cached,
                "tokens_reasoning": probe.result.usage.tokens_reasoning,
                "stop_reason": probe.result.stop_reason,
            }
        (out / f"{slug(model)}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        status = "ok " if probe.ok else "FAIL"
        if probe.result is not None:
            words = len(str((probe.result.data or {}).get("narration", "")).split())
            print(
                f"{status} {model:<40} {probe.result.latency_ms:>6} ms  "
                f"${probe.result.cost_usd:.5f}  reasoning={probe.reasoning}  "
                f"reasoning_tokens={probe.result.usage.tokens_reasoning}  "
                f"no_retention={probe.no_retention}  words={words}"
                f"{'  own-key' if probe.result.own_key else ''}"
            )
        else:
            print(f"{status} {model:<40} {probe.error}")
    return results


def ping_models(
    router_models: dict[str, Any], ledger: Ledger, *, timeout_s: float = 60.0
) -> list[tuple[str, bool, str]]:
    """Send the probe to every configured model by the route it would really use.

    Returns (name, usable, what happened) for each. Charged to the ``bakeoff`` line.
    """
    request = probe_request(timeout_s)
    out: list[tuple[str, bool, str]] = []
    for name, model in router_models.items():
        try:
            ledger.check("bakeoff", about_to_spend=0.10)
            result = model.complete(request)
        except BudgetExceeded as stop:
            out.append((name, False, str(stop)))
            break
        except LLMError as exc:
            out.append((name, False, f"{exc.kind}: {exc}"[:160]))
            continue
        ledger.record(
            budget="bakeoff", kind="llm", cost_usd=result.cost_usd, role="ping",
            model=result.model, usage=result.usage, latency_ms=result.latency_ms,
            bundled=result.own_key, note="route check",
        )  # fmt: skip
        usable = result.stop_reason == "end" and is_valid(result.data, PROBE_SCHEMA)
        words = len(str((result.data or {}).get("narration", "")).split())
        out.append(
            (
                name,
                usable,
                f"{result.latency_ms} ms, ${result.cost_usd:.5f}, {words} words, "
                f"{result.usage.tokens_reasoning} reasoning tokens, "
                f"{result.usage.tokens_cached} cached"
                + ("" if usable else f", stopped on {result.stop_reason}"),
            )
        )
    return out


def record_anthropic(
    models: dict[str, Any], ledger: Ledger, out_dir: Path | None = None, *, timeout_s: float = 60.0
) -> list[tuple[str, bool, str]]:
    """Record one real answer from each directly called Claude model.

    Needs an Anthropic credential in the environment. The saved files replace the
    hand-built shapes the adapter's tests use until then.
    """
    from paracosm.llm.anthropic_adapter import AnthropicModel

    out = (out_dir or FIXTURES_DIR) / "anthropic"
    request = probe_request(timeout_s)
    results: list[tuple[str, bool, str]] = []
    for name, model in models.items():
        if not isinstance(model, AnthropicModel):
            continue
        try:
            ledger.check("bakeoff", about_to_spend=0.10)
            result = model.complete(request)
        except (LLMError, BudgetExceeded) as exc:
            results.append((name, False, str(exc)[:200]))
            continue
        ledger.record(
            budget="bakeoff", kind="llm", cost_usd=result.cost_usd, role="fixture",
            model=result.model, usage=result.usage, latency_ms=result.latency_ms,
            note="fixture probe (direct)",
        )  # fmt: skip
        out.mkdir(parents=True, exist_ok=True)
        record = {
            "model": model.model,
            "thinking": model.thinking,
            "effort": model.effort,
            "response": model.last_raw.to_dict(),
            "measured": {"latency_ms": result.latency_ms, "cost_usd": result.cost_usd},
        }
        (out / f"{slug(model.model)}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        usable = result.stop_reason == "end" and is_valid(result.data, PROBE_SCHEMA)
        results.append((name, usable, f"{result.latency_ms} ms, ${result.cost_usd:.5f}"))
    return results
