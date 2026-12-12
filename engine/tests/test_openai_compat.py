"""The OpenRouter adapter, checked against real recorded answers.

The files under ``fixtures/openrouter`` were recorded on 12 Dec 2026 by
``python -m paracosm fixtures models``: one structured call per candidate model, sent
under a no-retention data policy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from paracosm.llm.base import LLMError, LLMRequest, SystemBlock
from paracosm.llm.openai_compat import OpenAICompat, _error_kind, parse_json_text
from paracosm.schema import SchemaError, for_vendor, is_valid, validate
from paracosm.tools.fixtures import CANDIDATE_MODELS, PROBE_SCHEMA, probe_request, slug

FIXTURES = Path(__file__).parent / "fixtures" / "openrouter"


def _record(model: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{slug(model)}.json").read_text(encoding="utf-8"))


def test_every_candidate_model_has_a_recording() -> None:
    missing = [m for m in CANDIDATE_MODELS if not (FIXTURES / f"{slug(m)}.json").exists()]
    assert missing == []


@pytest.mark.parametrize("model", CANDIDATE_MODELS)
def test_recorded_answers_parse_and_fit_the_schema(model: str) -> None:
    record = _record(model)
    adapter = OpenAICompat(model)
    result = adapter.parse(record["response"], probe_request(), latency_ms=1)
    if not record["ok"]:
        # A real answer that ran out of tokens while reasoning: reported, never trusted.
        assert result.stop_reason == "max_tokens" and result.data is None
        assert result.usage.tokens_reasoning > 0
        return
    assert result.stop_reason == "end" and not result.refused
    validate(result.data, PROBE_SCHEMA)
    assert result.data is not None
    assert result.data["outcome_echo"] == "success"
    assert 40 <= len(result.data["narration"].split()) <= 130
    assert len(result.data["choices"]) >= 2
    assert any(choice["advances_goal"] for choice in result.data["choices"])
    assert result.cost_usd > 0 and result.usage.tokens_out > 0
    assert record["no_retention_route"] is True


def test_spend_on_the_owners_own_vendor_key_is_counted() -> None:
    record = _record("anthropic/claude-haiku-5.5")
    usage = record["response"]["usage"]
    assert usage["is_byok"] is True and usage["cost"] == 0
    result = OpenAICompat("anthropic/claude-haiku-5.5").parse(
        record["response"], probe_request(), latency_ms=1
    )
    assert result.own_key is True
    assert result.cost_usd == pytest.approx(usage["cost_details"]["upstream_inference_cost"])
    # The cache marker on the system prompt took: this recording is the second call,
    # which read the prefix the first call had written.
    assert result.usage.tokens_cached + result.usage.tokens_cache_write > 0

    plain = _record("deepseek/deepseek-v4.1-flash-1017")
    result = OpenAICompat("deepseek/deepseek-v4.1-flash-1017").parse(
        plain["response"], probe_request(), latency_ms=1
    )
    assert result.own_key is False
    assert result.cost_usd == pytest.approx(plain["response"]["usage"]["cost"])


def test_which_models_can_turn_reasoning_off() -> None:
    """Recorded fact, kept as a test so a change in the recordings is noticed."""
    off = {m for m in CANDIDATE_MODELS if _record(m)["reasoning_setting"] == {"effort": "none"}}
    assert {
        "anthropic/claude-haiku-5.5",
        "deepseek/deepseek-v4.1-flash-1017",
        "openai/gpt-6-luna",
        "qwen/qwen4-35b-a3b",
        "moonshotai/kimi-k3.1-pro",
    } <= off


def _request(schema: dict[str, Any] | None = PROBE_SCHEMA) -> LLMRequest:
    return LLMRequest(
        role="narrator",
        system=(SystemBlock("Stable doctrine.", cache=True), SystemBlock("This scene.")),
        user="The player opens the door.",
        schema=schema,
        schema_name="scene",
        max_tokens=500,
    )


def test_request_body_sets_schema_reasoning_and_data_policy() -> None:
    adapter = OpenAICompat(
        "anthropic/claude-haiku-5.5",
        reasoning={"effort": "none"},
        provider={"require_parameters": True, "data_collection": "deny"},
    )
    body = adapter.build_body(_request())
    assert body["model"] == "anthropic/claude-haiku-5.5" and body["max_tokens"] == 500
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == "scene"
    assert body["reasoning"] == {"effort": "none"}
    assert body["provider"]["data_collection"] == "deny"
    system = body["messages"][0]["content"]
    assert system[0]["cache_control"] == {"type": "ephemeral"} and "cache_control" not in system[1]
    assert body["messages"][-1] == {"role": "user", "content": "The player opens the door."}

    other = OpenAICompat("deepseek/deepseek-v4.1-flash-1017").build_body(_request(schema=None))
    assert isinstance(other["messages"][0]["content"], str)  # no cache markers for others
    assert "response_format" not in other and "reasoning" not in other


def test_refusals_truncation_and_bad_json_are_told_apart() -> None:
    adapter = OpenAICompat("x/y")

    def answer(content: str | None, finish: str = "stop", **message: Any) -> dict[str, Any]:
        return {
            "choices": [{"finish_reason": finish, "message": {"content": content, **message}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001},
        }

    refused = adapter.parse(answer(None, refusal="I can't help with that."), _request(), 1)
    assert refused.refused and refused.data is None
    filtered = adapter.parse(answer("", finish="content_filter"), _request(), 1)
    assert filtered.refused
    cut = adapter.parse(answer('{"narration": "You', finish="length"), _request(), 1)
    assert cut.stop_reason == "max_tokens" and cut.data is None
    # An apology in place of the JSON is a refusal: it must never look like a broken
    # answer, because broken answers are retried on the next model.
    sorry = adapter.parse(answer("I'm sorry, I can't continue this story."), _request(), 1)
    assert sorry.refused and sorry.data is None
    with pytest.raises(LLMError) as bad:
        adapter.parse(answer("Here is your scene: the door opens."), _request(), 1)
    assert bad.value.kind == "bad_output" and not bad.value.is_outage
    with pytest.raises(LLMError) as down:
        adapter.parse({"error": {"code": 503, "message": "overloaded"}}, _request(), 1)
    assert down.value.kind == "server" and down.value.is_outage
    with pytest.raises(LLMError):
        adapter.parse({"choices": []}, _request(), 1)


@pytest.mark.parametrize(
    ("status", "kind", "outage"),
    [
        (429, "rate", True),
        (402, "rate", True),
        (408, "timeout", True),
        (500, "server", True),
        (503, "server", True),
        (400, "bad_request", False),
        (404, "bad_request", False),
        (401, "auth", False),
    ],
)
def test_only_outages_may_fall_back_to_another_model(status: int, kind: str, outage: bool) -> None:
    assert _error_kind(status) == kind
    assert LLMError(kind).is_outage is outage


def test_json_in_a_code_fence_is_accepted() -> None:
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_text('  {"a": 1}  ') == {"a": 1}
    assert parse_json_text("[1, 2]") is None
    assert parse_json_text("not json") is None


# -- the schema checker ------------------------------------------------------------------


def test_schema_checker_catches_what_a_model_gets_wrong() -> None:
    good = {
        "narration": "You open the door.",
        "outcome_echo": "success",
        "choices": [
            {"label": "Go in", "stat": "wits", "difficulty": "easy", "advances_goal": True}
        ],
    }
    validate(good, PROBE_SCHEMA)
    for broken, where in [
        ({**good, "outcome_echo": "triumph"}, "$.outcome_echo"),
        ({k: v for k, v in good.items() if k != "narration"}, "$.narration"),
        ({**good, "loot": ["a crown"]}, "$.loot"),
        ({**good, "choices": [{**good["choices"][0], "advances_goal": "yes"}]}, "$.choices[0]"),
        ({**good, "choices": "none"}, "$.choices"),
    ]:
        with pytest.raises(SchemaError) as err:
            validate(broken, PROBE_SCHEMA)
        assert err.value.path.startswith(where), (err.value.path, where)
    assert not is_valid(None, PROBE_SCHEMA)


def test_length_and_range_rules_are_enforced_here_and_hidden_from_vendors() -> None:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["choices", "damage"],
        "properties": {
            "choices": {
                "type": "array",
                "minItems": 2,
                "maxItems": 4,
                "items": {"type": "string", "maxLength": 60},
            },
            "damage": {"type": "integer", "minimum": 0, "maximum": 10},
        },
    }
    validate({"choices": ["a", "b"], "damage": 3}, schema)
    for broken in (
        {"choices": ["a"], "damage": 3},
        {"choices": ["a", "b", "c", "d", "e"], "damage": 3},
        {"choices": ["a", "x" * 61], "damage": 3},
        {"choices": ["a", "b"], "damage": 11},
        {"choices": ["a", "b"], "damage": True},
    ):
        assert not is_valid(broken, schema)
    sent = for_vendor(schema)
    assert "minItems" not in sent["properties"]["choices"]
    assert "maxLength" not in sent["properties"]["choices"]["items"]
    assert "maximum" not in sent["properties"]["damage"]
    assert sent["required"] == ["choices", "damage"] and sent["additionalProperties"] is False
