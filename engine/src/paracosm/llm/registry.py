"""Build the model router from ``config/models.toml``."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from paracosm.events import EventLog
from paracosm.llm.base import LLM
from paracosm.llm.costs import Ledger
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


def build_model(name: str, spec: Mapping[str, Any], defaults: Mapping[str, Any]) -> LLM:
    adapter = str(spec.get("adapter", "openrouter"))
    model = str(spec.get("model", ""))
    if not model:
        raise ModelConfigError(f"model {name} needs a model id")
    reasoning_name = str(spec.get("reasoning", "default"))
    if reasoning_name not in _REASONING:
        raise ModelConfigError(f"model {name}: unknown reasoning setting {reasoning_name!r}")
    if adapter == "openrouter":
        provider: dict[str, Any] = {"require_parameters": True}
        if bool(spec.get("no_retention", defaults.get("no_retention", True))):
            provider["data_collection"] = "deny"
        return OpenAICompat(
            model,
            name=name,
            reasoning=_REASONING[reasoning_name],
            provider=provider,
            extra_tokens=int(spec.get("extra_tokens", 0)),
        )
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
