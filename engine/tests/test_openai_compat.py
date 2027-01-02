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


def test_every_model_the_game_uses_has_a_recording() -> None:
    """A model is put to work only once its own answer is on file: that is where it is
    known which reasoning setting it takes and that a host which keeps nothing serves it."""
    from paracosm.llm.registry import load_router_config

    in_use = {
        str(spec.get("openrouter") or spec["model"])
        for spec in load_router_config()["models"].values()
    }
    assert "moonshotai/kimi-k3.2-flash" in in_use and in_use <= set(CANDIDATE_MODELS)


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
    # The everyday narrator of 31 Dec 2026 is one that cannot: asked to, its hosts answer
    # "Reasoning is mandatory", and the second try, at "low", is the one that was recorded.
    flash = _record("moonshotai/kimi-k3.2-flash")
    assert flash["reasoning_setting"] == {"effort": "low", "exclude": True}
    assert flash["attempts"] == 2 and "moonshotai/kimi-k3.2-flash" not in off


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


# -- a host that reasons when the model was told not to ------------------------------------------


def _scene_from(host: str, *, reasoning: int, cut: bool = False) -> dict[str, Any]:
    scene = '{"narration": "The stair turns.", "ok": true}'
    return {
        "provider": host,
        "choices": [{
            "finish_reason": "length" if cut else "stop",
            "message": {"content": scene[: 12 if cut else None]},
        }],
        "usage": {
            "prompt_tokens": 800, "completion_tokens": 1000 if cut else 60, "cost": 0.004,
            "completion_tokens_details": {"reasoning_tokens": reasoning},
        },
    }  # fmt: skip


def _quiet(**more: Any) -> OpenAICompat:
    return OpenAICompat(
        "moonshotai/kimi-k3.1-pro", reasoning={"effort": "none"},
        provider={"require_parameters": True, "data_collection": "deny"}, **more,
    )  # fmt: skip


def test_a_host_that_reasons_unasked_is_noticed_and_kept_away_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from paracosm.llm import openai_compat

    now = [1000.0]
    monkeypatch.setattr(openai_compat.time, "monotonic", lambda: now[0])
    adapter = _quiet()
    assert "ignore" not in adapter.build_body(_request())["provider"]
    # The answer as it really came on 13 Dec 2026: 800 hidden tokens, and the scene cut off.
    cut = adapter.parse(_scene_from("Wafer", reasoning=810, cut=True), _request(), 1)
    assert cut.stop_reason == "max_tokens" and cut.data is None
    assert cut.reasoned_unasked and cut.host == "Wafer"
    # From the next call on, the vendor is asked to keep away from that host.
    assert adapter.build_body(_request())["provider"]["ignore"] == ["Wafer"]
    good = adapter.parse(_scene_from("Fireworks", reasoning=0), _request(), 1)
    assert good.data is not None and not good.reasoned_unasked and good.host == "Fireworks"
    assert adapter.skipped() == ["Wafer"]
    # Not for ever: a host can mend its ways, and is tried again after six hours.
    now[0] += openai_compat.SHUN_SECONDS + 1
    assert adapter.skipped() == []
    assert "ignore" not in adapter.build_body(_request())["provider"]


def test_reasoning_that_was_allowed_is_nobodys_fault() -> None:
    thinker = OpenAICompat(
        "openai/gpt-6.2-sol", reasoning={"effort": "low", "exclude": True},
        provider={"require_parameters": True},
    )  # fmt: skip
    result = thinker.parse(_scene_from("OpenAI", reasoning=300), _request(), 1)
    assert not result.reasoned_unasked and thinker.skipped() == []
    # And a model left to its vendor's default was told nothing either way.
    plain = OpenAICompat("x/y", provider={"require_parameters": True})
    assert not plain.parse(_scene_from("Somewhere", reasoning=50), _request(), 1).reasoned_unasked


def test_hosts_named_in_the_settings_are_never_asked() -> None:
    adapter = _quiet(avoid=["Wafer"])
    assert adapter.build_body(_request())["provider"]["ignore"] == ["Wafer"]
    adapter.parse(_scene_from("Another", reasoning=5), _request(), 1)
    assert adapter.build_body(_request())["provider"]["ignore"] == ["Another", "Wafer"]


def test_the_premium_narrator_is_kept_from_the_host_that_cut_its_scenes_short() -> None:
    from paracosm.llm.registry import ModelConfigError, build_model, load_router_config

    config = load_router_config()
    kimi = build_model("kimi", config["models"]["kimi"], config.get("defaults", {}))
    assert isinstance(kimi, OpenAICompat) and kimi.told_not_to_reason
    assert "Wafer" in kimi.build_body(_request())["provider"]["ignore"]
    with pytest.raises(ModelConfigError, match="avoid_hosts"):
        build_model("kimi", {**config["models"]["kimi"], "avoid_hosts": "Wafer"}, {})


def test_a_model_can_have_a_host_that_is_asked_first() -> None:
    """Hosts of one model differ in what a scene costs there: one keeps the unchanging part
    of the instructions ready between calls and another does not. The vendor picks the
    cheapest list price by itself, which is not the cheapest scene."""
    from paracosm.llm.registry import ModelConfigError, build_model

    spec = {"model": "vendor/writer", "reasoning": "none", "first_hosts": ["Maker", "Second"]}
    model = build_model("writer", spec, {})
    assert isinstance(model, OpenAICompat)
    assert model.build_body(_request())["provider"]["order"] == ["Maker", "Second"]
    # Nothing is said about order for a model that names no host: the vendor chooses.
    plain = build_model("writer", {"model": "vendor/writer", "reasoning": "none"}, {})
    assert isinstance(plain, OpenAICompat)
    assert "order" not in plain.build_body(_request())["provider"]
    # A host that is being kept away from is not asked first either, and once none of
    # the named hosts is left the vendor chooses again.
    model.parse(_scene_from("Maker", reasoning=40), _request(), 1)
    body = model.build_body(_request())
    assert body["provider"]["ignore"] == ["Maker"] and body["provider"]["order"] == ["Second"]
    model.parse(_scene_from("Second", reasoning=40), _request(), 1)
    body = model.build_body(_request())
    assert body["provider"]["ignore"] == ["Maker", "Second"] and "order" not in body["provider"]
    for wrong in ("Maker", [3]):
        with pytest.raises(ModelConfigError, match="first_hosts is a list of host names"):
            build_model("writer", {**spec, "first_hosts": wrong}, {})


def test_a_model_can_be_kept_to_hosts_that_are_named() -> None:
    from paracosm.llm.registry import ModelConfigError, build_model

    spec = {"model": "vendor/writer", "reasoning": "none"}
    plain = build_model("writer", spec, {})
    held = build_model("writer", {**spec, "only_hosts": ["Maker", "Second"]}, {})
    assert isinstance(plain, OpenAICompat) and isinstance(held, OpenAICompat)
    assert "only" not in plain.build_body(_request())["provider"]
    assert held.build_body(_request())["provider"]["only"] == ["Maker", "Second"]
    for wrong in ("Maker", [3]):
        with pytest.raises(ModelConfigError, match="only_hosts is a list of host names"):
            build_model("writer", {**spec, "only_hosts": wrong}, {})


def test_a_model_can_be_kept_to_hosts_that_keep_nothing() -> None:
    """The setting called no_retention keeps away hosts that collect or train on what they
    are sent. The vendor lets through some that keep it for a time: its stricter word is
    zdr, and a model (or every model) is held to that by name."""
    from paracosm.llm.registry import build_model

    spec = {"model": "vendor/writer", "reasoning": "none"}

    def sent(more: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
        model = build_model("writer", {**spec, **more}, defaults)
        assert isinstance(model, OpenAICompat)
        provider: dict[str, Any] = model.build_body(_request())["provider"]
        return provider

    assert "zdr" not in sent({}, {})
    kept = sent({"zdr_only": True}, {})
    assert kept["zdr"] is True and kept["data_collection"] == "deny"
    # Said once for every model, and taken back for one that no such host serves.
    assert sent({}, {"zdr_only": True})["zdr"] is True
    assert "zdr" not in sent({"zdr_only": False}, {"zdr_only": True})


def test_what_players_write_goes_to_hosts_that_keep_nothing() -> None:
    """The owner's word, 2 January 2027. The privacy notice says it of the hosts behind
    every model that is not Claude, so each of those the game asks first is held to the
    vendor's list by name. The ones that stand in when those are down are Claude, whose
    maker the notice speaks of apart, and GPT. No host of GPT's keeps nothing, so the
    notice names the two companies that may answer, and the game asks nobody else."""
    from paracosm.llm.registry import build_model, load_router_config

    config = load_router_config()
    models, roles = config["models"], config["roles"]
    first = {chain[0] for tiers in roles.values() for chain in tiers.values()}
    held = {name for name in first if models[name]["adapter"] == "openrouter"}
    assert held == {"deepseek-flash", "kimi-flash", "kimi"}
    for name in held:
        model = build_model(name, models[name], config["defaults"])
        assert isinstance(model, OpenAICompat)
        assert model.build_body(_request())["provider"]["zdr"] is True, name
    rest = {name for tiers in roles.values() for chain in tiers.values() for name in chain} - held
    assert rest == {"haiku", "sonnet", "fable", "gpt-sol", "gpt-astra"}
    for name in ("gpt-sol", "gpt-astra"):
        stand_in = build_model(name, models[name], config["defaults"])
        assert isinstance(stand_in, OpenAICompat)
        assert stand_in.build_body(_request())["provider"]["only"] == ["OpenAI", "Azure"], name


def test_the_everyday_narrator_is_the_one_the_owner_chose_and_nothing_else_moved() -> None:
    """31 Dec 2026: the everyday narrator changed, at the owner's word, to a model that was
    checked beside the one before it (docs/design/BAKEOFF.md). The referee, the planner and
    the dearer narrators were to be left as they were."""
    from paracosm.llm.registry import build_model, load_router_config

    config = load_router_config()
    roles = config["roles"]
    assert roles["narrator"]["default"] == ["kimi-flash", "haiku"]
    assert roles["referee"] == {"default": ["deepseek-flash", "haiku"]}
    assert roles["planner"]["default"] == ["deepseek-flash", "haiku"]
    assert roles["narrator"]["premium"] == ["kimi", "gpt-sol"]
    assert roles["narrator"]["top"] == ["fable", "gpt-astra"]
    flash = build_model("kimi-flash", config["models"]["kimi-flash"], config.get("defaults", {}))
    assert isinstance(flash, OpenAICompat) and flash.model == "moonshotai/kimi-k3.2-flash"
    body = flash.build_body(_request())
    # Only hosts that keep nothing of what players write. Its maker's own is cheaper and is
    # not one of them: for a few hours that day it was asked first, and must not be again.
    assert body["provider"]["zdr"] is True and body["provider"]["data_collection"] == "deny"
    assert body["provider"]["order"] == ["Modal", "DigitalOcean"]
    # It cannot be told not to reason, so it is given room to, beside the scene.
    assert body["reasoning"] == {"effort": "low", "exclude": True}
    assert body["max_tokens"] == _request().max_tokens + 1000 and not flash.told_not_to_reason
    # The model before it is still there to go back to.
    assert config["models"]["deepseek-flash"]["model"] == "deepseek/deepseek-v4.1-flash-1017"
