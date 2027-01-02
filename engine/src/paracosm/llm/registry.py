"""Build the model router from ``config/models.toml``."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from paracosm.events import EventLog
from paracosm.llm.anthropic_adapter import (
    EFFORTS,
    THINKING_MODES,
    AnthropicModel,
    credentials_present,
    sdk_installed,
)
from paracosm.llm.base import LLM
from paracosm.llm.costs import Ledger, Price
from paracosm.llm.fakes import scripted_models
from paracosm.llm.openai_compat import OpenAICompat
from paracosm.llm.roles import ModelRouter
from paracosm.paths import CONFIG_DIR

MODELS_PATH = CONFIG_DIR / "models.toml"
ROLES = ("referee", "narrator", "planner")

_REASONING: dict[str, dict[str, Any] | None] = {
    "none": {"effort": "none"},
    "low": {"effort": "low", "exclude": True},
    "medium": {"effort": "medium", "exclude": True},
    "high": {"effort": "high", "exclude": True},
    "default": None,
}


class ModelConfigError(ValueError):
    pass


def claude_route(defaults: Mapping[str, Any]) -> str:
    """How Claude models are reached from this process: "direct" or "openrouter"."""
    wanted = str(defaults.get("claude_route", "auto"))
    if wanted not in ("auto", "direct", "openrouter"):
        raise ModelConfigError(f"claude_route must be auto, direct or openrouter, not {wanted!r}")
    if wanted != "auto":
        return wanted
    return "direct" if credentials_present() and sdk_installed() else "openrouter"


def _price(name: str, spec: Mapping[str, Any]) -> Price | None:
    raw = spec.get("price")
    if raw is None:
        return None
    try:
        return Price(
            input=float(raw["input"]),
            output=float(raw["output"]),
            cached_input=float(raw["cached_input"]) if "cached_input" in raw else None,
            cache_write=float(raw["cache_write"]) if "cache_write" in raw else None,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelConfigError(f"model {name}: price needs input and output numbers") from exc


def _hosts(name: str, spec: Mapping[str, Any], setting: str) -> list[str]:
    hosts = spec.get(setting, [])
    if not isinstance(hosts, list) or not all(isinstance(host, str) for host in hosts):
        raise ModelConfigError(f"model {name}: {setting} is a list of host names")
    return hosts


def _openrouter(
    name: str, model: str, reasoning: dict[str, Any] | None, spec: Mapping[str, Any],
    defaults: Mapping[str, Any],
) -> LLM:  # fmt: skip
    provider: dict[str, Any] = {"require_parameters": True}
    if bool(spec.get("no_retention", defaults.get("no_retention", True))):
        provider["data_collection"] = "deny"
    if bool(spec.get("zdr_only", defaults.get("zdr_only", False))):
        # Only hosts on the vendor's own list of those that store nothing once they have
        # answered. The line above is weaker than it sounds: it keeps away the hosts that
        # train on what they are sent, and lets through some that keep it for a time.
        provider["zdr"] = True
    if only := _hosts(name, spec, "only_hosts"):
        # Nobody else, whoever is down: these are the companies the privacy notice names.
        provider["only"] = list(only)
    if first := _hosts(name, spec, "first_hosts"):
        # Asked first, in this order. The model's other hosts still answer when these cannot.
        provider["order"] = list(first)
    return OpenAICompat(
        model,
        name=name,
        reasoning=reasoning,
        provider=provider,
        extra_tokens=int(spec.get("extra_tokens", 0)),
        avoid=_hosts(name, spec, "avoid_hosts"),
    )


def build_model(name: str, spec: Mapping[str, Any], defaults: Mapping[str, Any]) -> LLM:
    adapter = str(spec.get("adapter", "openrouter"))
    model = str(spec.get("model", ""))
    if not model:
        raise ModelConfigError(f"model {name} needs a model id")
    if adapter == "anthropic":
        thinking = str(spec.get("thinking", "disabled"))
        effort = str(spec.get("effort", "low"))
        if thinking not in THINKING_MODES or effort not in EFFORTS:
            raise ModelConfigError(f"model {name}: unknown thinking or effort setting")
        price = _price(name, spec)
        if price is None:
            raise ModelConfigError(f"model {name}: a directly called model needs a price")
        if claude_route(defaults) == "direct":
            return AnthropicModel(
                model, name=name, price=price, thinking=thinking, effort=effort,
                extra_tokens=int(spec.get("extra_tokens", 0)),
            )  # fmt: skip
        twin = str(spec.get("openrouter", ""))
        if not twin:
            raise ModelConfigError(f"model {name}: no Anthropic credential and no openrouter id")
        # The same intent through OpenRouter: off where the model can be turned off,
        # otherwise as little hidden reasoning as it accepts, kept out of the answer.
        reasoning: dict[str, Any] = (
            {"effort": "none"} if thinking == "disabled" else {"effort": effort, "exclude": True}
        )
        return _openrouter(name, twin, reasoning, spec, defaults)
    reasoning_name = str(spec.get("reasoning", "default"))
    if reasoning_name not in _REASONING:
        raise ModelConfigError(f"model {name}: unknown reasoning setting {reasoning_name!r}")
    if adapter == "openrouter":
        return _openrouter(name, model, _REASONING[reasoning_name], spec, defaults)
    if adapter == "local":
        return OpenAICompat(
            model,
            name=name,
            url=str(spec.get("url", "http://127.0.0.1:8080/v1/chat/completions")),
            api_key_env=str(spec.get("api_key_env", "LOCAL_LLM_KEY")),
            reasoning=_REASONING[reasoning_name],
            cache_control=False,
            send_usage_flag=False,
        )
    raise ModelConfigError(f"model {name}: unknown adapter {adapter!r}")


def load_router_config(path: Path | None = None) -> dict[str, Any]:
    with open(path or MODELS_PATH, "rb") as fh:
        return tomllib.load(fh)


def build_router(
    ledger: Ledger,
    events: EventLog | None = None,
    *,
    fake: bool = False,
    path: Path | None = None,
) -> ModelRouter:
    if fake:
        model = scripted_models()
        routes = {role: {"default": [model.name]} for role in ROLES}
        return ModelRouter({model.name: model}, routes, ledger, events)
    raw = load_router_config(path)
    defaults = raw.get("defaults", {})
    models = {
        name: build_model(name, spec, defaults) for name, spec in raw.get("models", {}).items()
    }
    routes = {
        role: {tier: list(chain) for tier, chain in tiers.items()}
        for role, tiers in raw.get("roles", {}).items()
    }
    for role in ROLES:
        if "default" not in routes.get(role, {}):
            raise ModelConfigError(f"role {role} needs a default chain of models")
    return ModelRouter(models, routes, ledger, events)
