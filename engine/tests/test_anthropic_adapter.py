"""The direct Claude adapter, exercised on the SDK's own response and error types.

No request leaves the machine: a stub client stands where the SDK's client would be. The
response shapes are built from Anthropic's published types, not from a live recording.
Until a real recording replaces them (``paracosm fixtures anthropic``, which needs a key),
this adapter is proven against the SDK's types and unproven against the service.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from paracosm.llm.anthropic_adapter import AnthropicModel
from paracosm.llm.base import LLMError, LLMRequest, SystemBlock
from paracosm.llm.costs import Price
from paracosm.llm.registry import ModelConfigError, build_model, claude_route

anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")

HAIKU = Price(input=0.10, output=0.50, cached_input=0.01, cache_write=0.125)
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["narration", "mood"],
    "properties": {
        "narration": {"type": "string", "maxLength": 900},
        "mood": {"type": "integer", "minimum": 1, "maximum": 5},
        "choices": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 60}},
    },
}
ANSWER = {"narration": "Rain comes sideways off the sea.", "mood": 3, "choices": ["Climb"]}


def message(**changes: Any) -> Any:
    base: dict[str, Any] = {
        "id": "msg_01XFDUDYJgAACzvnptvVoYEL",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": json.dumps(ANSWER)}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": 420,
            "output_tokens": 380,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1150,
        },
    }
    base.update(changes)
    return anthropic.types.Message.model_validate(base)


class StubClient:
    """Stands in for ``anthropic.Anthropic``: records what was asked, answers as told."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[dict[str, Any]] = []
        self.options: list[dict[str, Any]] = []

    def with_options(self, **options: Any) -> StubClient:
        self.options.append(options)
        return self

    @property
    def messages(self) -> StubClient:
        return self

    def create(self, **params: Any) -> Any:
        self.calls.append(params)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def request(**changes: Any) -> LLMRequest:
    base: dict[str, Any] = {
        "role": "narrator",
        "system": (SystemBlock("DOCTRINE", cache=True), SystemBlock("THIS CAMPAIGN", cache=True)),
        "user": "WHAT JUST HAPPENED",
        "schema": SCHEMA,
        "max_tokens": 1000,
        "timeout_s": 12.5,
    }
    base.update(changes)
    return LLMRequest(**base)


def model(answer: Any, **settings: Any) -> tuple[AnthropicModel, StubClient]:
    client = StubClient(answer)
    settings.setdefault("price", HAIKU)
    return AnthropicModel("claude-haiku-5-5", name="haiku", client=client, **settings), client


# -- what is sent -----------------------------------------------------------------------------


def test_a_call_sets_schema_thinking_effort_caching_and_the_engines_own_deadline() -> None:
    llm, client = model(message())
    llm.complete(request())
    (sent,) = client.calls
    assert sent["model"] == "claude-haiku-5-5" and sent["max_tokens"] == 1000
    assert sent["messages"] == [{"role": "user", "content": "WHAT JUST HAPPENED"}]
    assert sent["system"] == [
        {"type": "text", "text": "DOCTRINE", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "THIS CAMPAIGN", "cache_control": {"type": "ephemeral"}},
    ]
    assert sent["thinking"] == {"type": "disabled"}
    assert sent["output_config"]["effort"] == "low"
    # The engine owns the time budget: its deadline goes on the call and the SDK retries nothing.
    assert client.options == [{"timeout": 12.5, "max_retries": 0}]
    # No sampling parameters (current models reject them) and no refusal fallback (a
    # refusal ends the turn here; it is never re-run on another model).
    assert not {"temperature", "top_p", "top_k", "fallbacks", "betas", "tools"} & set(sent)


def test_the_schema_sent_keeps_only_what_strict_output_accepts() -> None:
    llm, client = model(message())
    llm.complete(request())
    schema = client.calls[0]["output_config"]["format"]
    assert schema["type"] == "json_schema"
    text = json.dumps(schema["schema"])
    assert not any(word in text for word in ("maxLength", "minimum", "maximum", "maxItems"))
    assert schema["schema"]["additionalProperties"] is False
    assert schema["schema"]["required"] == ["narration", "mood"]
    assert "maxLength" in json.dumps(SCHEMA)  # the engine's own copy still has its limits


@pytest.mark.parametrize(
    ("thinking", "sent"),
    [("disabled", {"type": "disabled"}), ("between_tools", {"type": "between_tools"}),
     ("adaptive", None)],
)  # fmt: skip
def test_each_model_gets_the_thinking_switch_it_accepts(thinking: str, sent: Any) -> None:
    llm, client = model(message(), thinking=thinking, effort="medium", extra_tokens=800)
    llm.complete(request())
    params = client.calls[0]
    assert params.get("thinking") == sent  # a model that always thinks is sent no switch
    assert params["output_config"]["effort"] == "medium"
    assert params["max_tokens"] == 1800  # room, so thinking does not eat the scene


def test_a_request_can_ask_for_more_effort_and_plain_text() -> None:
    llm, client = model(message(content=[{"type": "text", "text": "Just prose."}]))
    result = llm.complete(request(schema=None, effort="high", system=()))
    params = client.calls[0]
    assert params["output_config"] == {"effort": "high"} and "system" not in params
    assert result.text == "Just prose." and result.data is None
    with pytest.raises(ValueError, match="thinking must be one of"):
        AnthropicModel("claude-haiku-5-5", price=HAIKU, thinking="off")
    with pytest.raises(ValueError, match="effort must be one of"):
        AnthropicModel("claude-haiku-5-5", price=HAIKU, effort="extreme")


# -- what comes back ---------------------------------------------------------------------------


def test_an_answer_is_read_with_its_usage_and_priced_from_the_rate_card() -> None:
    llm, _ = model(message())
    result = llm.complete(request())
    assert result.data == ANSWER and result.stop_reason == "end" and not result.refused
    assert result.model == "claude-haiku-5-5" and result.request_id
    usage = result.usage
    assert (usage.tokens_in, usage.tokens_out, usage.tokens_cached) == (420, 380, 1150)
    expected = (420 * 0.10 + 380 * 0.50 + 1150 * 0.01) / 1_000_000
    assert result.cost_usd == pytest.approx(expected)
    assert not result.own_key  # billed by Anthropic to the key in use: plain cash


def test_cache_writes_and_thinking_tokens_are_counted() -> None:
    usage = {
        "input_tokens": 300, "output_tokens": 900, "cache_creation_input_tokens": 1400,
        "cache_read_input_tokens": 0, "output_tokens_details": {"thinking_tokens": 520},
    }  # fmt: skip
    llm, _ = model(message(usage=usage))
    result = llm.complete(request())
    assert result.usage.tokens_cache_write == 1400 and result.usage.tokens_reasoning == 520
    assert result.cost_usd == pytest.approx((300 * 0.10 + 900 * 0.50 + 1400 * 0.125) / 1e6)


def test_thinking_blocks_before_the_answer_are_skipped() -> None:
    content = [
        {"type": "thinking", "thinking": "", "signature": "c2lnbmF0dXJl"},
        {"type": "text", "text": json.dumps(ANSWER)},
    ]
    llm, _ = model(message(content=content), thinking="adaptive")
    assert llm.complete(request()).data == ANSWER


def test_a_refusal_comes_back_as_a_refusal_with_its_category() -> None:
    declined = message(
        content=[],
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "general_harms", "explanation": None},
    )
    llm, client = model(declined)
    result = llm.complete(request())
    assert result.refused and result.stop_reason == "refusal" and result.data is None
    assert result.detail == "general_harms"
    assert len(client.calls) == 1  # asked once: a refusal is an answer


def test_an_apology_where_a_scene_was_asked_for_is_a_refusal_not_a_fault() -> None:
    sorry = message(content=[{"type": "text", "text": "I'm sorry, but I can't continue this."}])
    llm, _ = model(sorry)
    assert llm.complete(request()).refused
    garbage = message(content=[{"type": "text", "text": "The lighthouse stands"}])
    llm, _ = model(garbage)
    with pytest.raises(LLMError) as bad:
        llm.complete(request())
    assert bad.value.kind == "bad_output" and not bad.value.is_outage


def test_a_cut_off_answer_is_reported_as_cut_off() -> None:
    cut = message(content=[{"type": "text", "text": '{"narration": "Rain co'}],
                  stop_reason="max_tokens")  # fmt: skip
    llm, _ = model(cut)
    result = llm.complete(request())
    assert result.stop_reason == "max_tokens" and result.data is None and not result.refused


# -- failures: which ones may fall back to another model -----------------------------------------


def _status(code: int, kind: type[Exception], text: str = "no") -> Exception:
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(
        code, request=req, json={"type": "error", "error": {"message": text}}
    )
    return kind(text, response=response, body=None)  # type: ignore[call-arg]


def _failures() -> list[tuple[Exception, str, bool]]:
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return [
        (anthropic.APITimeoutError(req), "timeout", True),
        (anthropic.APIConnectionError(request=req), "network", True),
        (_status(429, anthropic.RateLimitError), "rate", True),
        (_status(529, anthropic.OverloadedError), "server", True),
        (_status(500, anthropic.InternalServerError), "server", True),
        (_status(408, anthropic.RequestTimeoutError), "timeout", True),
        (_status(401, anthropic.AuthenticationError), "auth", False),
        (_status(403, anthropic.PermissionDeniedError), "auth", False),
        (_status(400, anthropic.BadRequestError, "thinking: disabled is not supported"),
         "bad_request", False),
        (_status(404, anthropic.NotFoundError), "bad_request", False),
    ]  # fmt: skip


@pytest.mark.parametrize(("failure", "kind", "outage"), _failures())
def test_failures_are_sorted_into_outages_and_faults(
    failure: Exception, kind: str, outage: bool
) -> None:
    llm, client = model(failure)
    with pytest.raises(LLMError) as raised:
        llm.complete(request())
    assert raised.value.kind == kind and raised.value.is_outage is outage
    assert "haiku" in str(raised.value)
    assert len(client.calls) == 1  # the adapter never retries: the engine decides


# -- which route a Claude model takes ------------------------------------------------------------

SPEC = {
    "adapter": "anthropic", "model": "claude-sonnet-5-5",
    "openrouter": "anthropic/claude-sonnet-5.5",
    "thinking": "between_tools", "effort": "low", "extra_tokens": 400,
    "price": {"input": 2.0, "output": 10.0, "cached_input": 0.10, "cache_write": 2.5},
}  # fmt: skip


def test_claude_is_called_directly_when_a_key_is_present_and_through_openrouter_when_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert claude_route({}) == "openrouter"
    via = build_model("sonnet", SPEC, {"no_retention": True})
    assert type(via).__name__ == "OpenAICompat" and via.name == "sonnet"
    assert via.model == "anthropic/claude-sonnet-5.5"  # type: ignore[attr-defined]
    assert via.reasoning == {"effort": "low", "exclude": True}  # type: ignore[attr-defined]
    assert via.provider == {"require_parameters": True, "data_collection": "deny"}  # type: ignore[attr-defined]
    off = build_model("haiku", {**SPEC, "thinking": "disabled"}, {})
    assert off.reasoning == {"effort": "none"}  # type: ignore[attr-defined]

    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-key")
    assert (
        claude_route({}) == "direct"
        and claude_route({"claude_route": "openrouter"}) == "openrouter"
    )
    direct = build_model("sonnet", SPEC, {})
    assert isinstance(direct, AnthropicModel) and direct.model == "claude-sonnet-5-5"
    assert (direct.thinking, direct.effort, direct.extra_tokens) == ("between_tools", "low", 400)
    assert direct.price.cached_input == 0.10

    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert claude_route({"claude_route": "direct"}) == "direct"  # the owner's say overrides


def test_a_claude_model_that_cannot_be_reached_or_priced_is_a_config_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    no_twin = {k: v for k, v in SPEC.items() if k != "openrouter"}
    with pytest.raises(ModelConfigError, match="no Anthropic credential and no openrouter id"):
        build_model("sonnet", no_twin, {})
    with pytest.raises(ModelConfigError, match="needs a price"):
        build_model("sonnet", {k: v for k, v in SPEC.items() if k != "price"}, {})
    with pytest.raises(ModelConfigError, match="unknown thinking or effort"):
        build_model("sonnet", {**SPEC, "thinking": "off"}, {})
    with pytest.raises(ModelConfigError, match="claude_route must be"):
        claude_route({"claude_route": "sometimes"})


def test_the_shipped_model_list_builds_on_either_route(monkeypatch: pytest.MonkeyPatch) -> None:
    from paracosm.llm.registry import load_router_config

    raw = load_router_config()
    for key in (None, "placeholder-not-a-key"):
        if key is None:
            monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        else:
            monkeypatch.setenv("ANTHROPIC_API_KEY", key)
        built = {n: build_model(n, spec, raw["defaults"]) for n, spec in raw["models"].items()}
        claude = [n for n, m in built.items() if isinstance(m, AnthropicModel)]
        assert sorted(claude) == ([] if key is None else ["fable", "haiku", "opus", "sonnet"])
    for role, tiers in raw["roles"].items():
        assert "default" in tiers and len(tiers["default"]) >= 2, f"{role} needs a fallback"
        assert all(name in raw["models"] for chain in tiers.values() for name in chain)
