"""Which model answers which call, and what part of each prompt stays the same.

A player's plan picks the chain of models for each role and beat. And the stable part of
every prompt must be byte-for-byte identical from turn to turn, or the vendor's prompt
cache never hits and every turn is paid for in full.
"""

from __future__ import annotations

import io
from typing import Any

from helpers import FixedDice
from paracosm.app import Services
from paracosm.core.engine import Engine
from paracosm.core.jobs import JobRunner
from paracosm.core.stories import PLAN_JOB
from paracosm.game.demo import DEMO_ID, demo_library
from paracosm.llm.base import FakeLLM, LLMRequest
from paracosm.llm.fakes import scripted_models
from paracosm.llm.roles import ModelRouter
from paracosm.terminal import TerminalSession

IDEA = "A night market on a frozen lake where you can buy back one thing you have lost"


def tiered_engine(services: Services) -> tuple[Engine, dict[str, FakeLLM]]:
    models = {name: scripted_models(name) for name in ("everyday", "premium", "top")}
    routes = {
        role: {"default": ["everyday"], "premium": ["premium"], "top": ["top"]}
        for role in ("referee", "narrator", "planner")
    }
    router = ModelRouter(models, routes, services.ledger, services.events)
    return Engine(services, router, demo_library(), FixedDice(seed=4)), models


def kinds(model: FakeLLM) -> list[str]:
    """What a model was asked for, as "role:beat" strings in order."""
    out = []
    for call in model.calls:
        context = call.meta.get("context", {})
        beat = context.get("kind") or context.get("mode") or "scene"
        out.append(f"{call.role}:{beat}")
    return out


def play_out(session: TerminalSession, runner: JobRunner | None = None) -> None:
    for step in range(60):
        if session.ended():
            return
        session.send("look for a way through" if step == 1 else "1")
        if runner is not None:
            runner.run_due()
    raise AssertionError("the story never ended")


def test_everyone_plays_on_the_everyday_chain_until_a_plan_says_otherwise(
    services: Services,
) -> None:
    engine, models = tiered_engine(services)
    session = TerminalSession(services, engine, io.StringIO())
    session.start(DEMO_ID)
    play_out(session)
    assert models["premium"].calls == [] and models["top"].calls == []
    asked = kinds(models["everyday"])
    assert "referee:scene" in asked and "narrator:scene" in asked and asked[-1] == "narrator:ending"


def test_a_plan_can_put_each_role_and_beat_on_its_own_chain(services: Services) -> None:
    engine, models = tiered_engine(services)
    seen: list[tuple[str, str]] = []

    def tier_for(player: Any, role: str, beat: str) -> str:
        assert player is not None and player.id.startswith("pl_")
        seen.append((role, beat))
        if role == "narrator":
            return "top" if beat == "ending" else "premium"  # the top writer on the key beat
        if role == "planner":
            return "top" if beat == "plan" else "premium"
        return "default"

    engine.tier_for = tier_for
    runner = JobRunner(engine.jobs, {PLAN_JOB: engine.stories.plan_job})
    session = TerminalSession(services, engine, io.StringIO())
    session.send("/build " + IDEA)
    runner.run_due()
    play_out(session, runner)

    assert kinds(models["everyday"]) == ["referee:scene"]  # the one typed action
    premium = kinds(models["premium"])
    # The finale is a scene like any other for this, and so is the scene that puts a choice
    # where an earlier chapter closes: the top writer is kept for the ending.
    assert premium[0] == "planner:opening"
    assert set(premium[1:]) == {"narrator:scene", "narrator:crossroads", "narrator:finale"}
    assert premium.count("narrator:crossroads") == 1 and premium.count("narrator:finale") == 1
    assert premium.index("narrator:crossroads") < premium.index("narrator:finale")
    assert kinds(models["top"]) == ["planner:plan", "narrator:ending"]
    assert {("planner", "opening"), ("planner", "plan"), ("referee", "scene"),
            ("narrator", "scene"), ("narrator", "crossroads"), ("narrator", "finale"),
            ("narrator", "ending")} == set(seen)  # fmt: skip
    # The plan was written on the chain chosen when the story began, not on whatever the
    # player's plan is by the time the background job runs.
    rows = services.db.query("SELECT model, role FROM usage_ledger ORDER BY id")
    assert {(r["model"], r["role"]) for r in rows} == {
        ("premium", "planner"), ("top", "planner"), ("everyday", "referee"),
        ("premium", "narrator"), ("top", "narrator"),
    }  # fmt: skip


# -- the cached prefix ------------------------------------------------------------------------


def narrator_calls(model: FakeLLM) -> list[LLMRequest]:
    return [c for c in model.calls if c.role == "narrator"]


def test_the_stable_part_of_every_prompt_is_identical_from_turn_to_turn(
    services: Services,
) -> None:
    engine, models = tiered_engine(services)
    first = TerminalSession(services, engine, io.StringIO(), who="first")
    first.start(DEMO_ID)
    play_out(first)
    second = TerminalSession(services, engine, io.StringIO(), who="second")
    second.start(DEMO_ID)
    second.send("4")  # play someone else
    second.send("2")
    play_out(second)

    calls = narrator_calls(models["everyday"])
    assert len(calls) >= 12
    # Block one is the doctrine: the same bytes for every turn of every table.
    doctrines = {c.system[0].text for c in calls}
    assert len(doctrines) == 1 and all(c.system[0].cache for c in calls)
    doctrine = doctrines.pop()
    assert "You are Paracosm" in doctrine and len(doctrine) > 2500  # long enough to be cached

    # Block two belongs to one campaign: the same bytes for every turn of a chapter, so it
    # changes at most twice in a three-chapter story.
    for table_id in (first.table.id, second.table.id):
        mine = [c for c in calls if c.meta["table_id"] == table_id]
        blocks = [c.system[1].text for c in mine]
        changes = sum(1 for a, b in zip(blocks, blocks[1:], strict=False) if a != b)
        assert changes <= 2, f"the campaign block changed {changes} times in one story"
        assert all(c.system[1].cache for c in mine)
        # Everything that moves every turn is in the user part, after the cached prefix.
        assert len({c.user for c in mine}) == len(mine)
    one, two = (
        next(c for c in calls if c.meta["table_id"] == t) for t in (first.table.id, second.table.id)
    )
    assert "Mira Voss" in one.system[1].text and "Tobias Kell" in two.system[1].text

    # Nothing that changes from turn to turn has leaked into the cached blocks.
    for call in calls:
        prefix = call.system[0].text + call.system[1].text
        for volatile in ("STORY SO FAR", "WHAT JUST HAPPENED", "CLOCK:", "HP ", "Outcome:"):
            assert volatile not in prefix, volatile
        assert "WHAT JUST HAPPENED" in call.user and "CLOCK:" in call.user


def test_referee_and_planner_prompts_also_lead_with_a_stable_cached_block(
    services: Services,
) -> None:
    engine, models = tiered_engine(services)
    for who in ("a", "b"):
        session = TerminalSession(services, engine, io.StringIO(), who=who)
        session.send("/build " + IDEA + (" at midnight" if who == "b" else ""))
        session.send("search the nearest stall")
        session.send("ask the stallkeeper about the collector")
    for role, expected in (("referee", 4), ("planner", 2)):
        calls = [c for c in models["everyday"].calls if c.role == role]
        assert len(calls) == expected, role
        assert len({c.system[0].text for c in calls}) == 1 and all(c.system[0].cache for c in calls)
        assert len({c.user for c in calls}) >= 2  # what varies is in the user part
        # A player's own words never sit in the cached prefix.
        assert not any("stall" in block.text.lower() and block.cache for c in calls
                       for block in c.system[:1] if role == "planner")  # fmt: skip


# -- a model whose host reasoned when told not to -------------------------------------------------


class Flaky:
    """A model that is cut off by its host's hidden reasoning a set number of times, and
    then answers. What it is asked is kept."""

    def __init__(self, name: str, cut_off: int) -> None:
        self.name, self.cut_off, self.asked = name, cut_off, 0

    def complete(self, request: LLMRequest) -> Any:
        from paracosm.llm.base import LLMResult
        from paracosm.llm.costs import Usage

        self.asked += 1
        if self.asked <= self.cut_off:
            return LLMResult(
                text='{"narr', data=None, model=self.name, usage=Usage(800, 1000, 0, 0, 810),
                cost_usd=0.008, latency_ms=5, stop_reason="max_tokens", host="Wafer",
                reasoned_unasked=True,
            )  # fmt: skip
        return LLMResult(text="{}", data={"ok": True}, model=self.name, usage=Usage(800, 60),
                         cost_usd=0.004, latency_ms=5, host="Fireworks")  # fmt: skip


def _ask(services: Services, models: dict[str, Any]) -> tuple[Any, list[str]]:
    router = ModelRouter(models, {"narrator": {"default": list(models)}}, services.ledger,
                         services.events)  # fmt: skip
    request = LLMRequest(role="narrator", system=(), user="go", schema={"type": "object"},
                         schema_name="scene", meta={"turn_id": "t_1"})  # fmt: skip
    result = router.call("narrator", request)
    return result, [e["name"] for e in services.events.recent(limit=10)]


def test_a_scene_eaten_by_hidden_reasoning_is_asked_for_again_from_the_same_model(
    services: Services,
) -> None:
    first, second = Flaky("premium", cut_off=1), Flaky("dearer", cut_off=0)
    result, events = _ask(services, {"premium": first, "dearer": second})
    # The same model, on another host, before the dearer one is troubled.
    assert result.model == "premium" and result.host == "Fireworks"
    assert first.asked == 2 and second.asked == 0
    assert "model.reasoned" in events and "turn.fallback" in events
    # Both calls were paid for, and both are in the books.
    paid = services.db.query("SELECT cost_usd FROM usage_ledger WHERE model = 'premium'")
    assert sorted(float(row["cost_usd"]) for row in paid) == [0.004, 0.008]


def test_a_question_put_to_one_model_twice_in_a_turn_is_booked_twice(services: Services) -> None:
    """A call is booked once however often its turn is played over, by a key made of the
    turn, the role and the model's place in the chain. A second reading asked for on
    purpose (``take``) is another call, and is booked as one."""
    model = Flaky("everyday", cut_off=0)
    router = ModelRouter({"everyday": model}, {"narrator": {"default": ["everyday"]}},
                         services.ledger, services.events)  # fmt: skip
    request = LLMRequest(role="narrator", system=(), user="go", schema={"type": "object"},
                         schema_name="scene", meta={"turn_id": "t_1"})  # fmt: skip

    def booked() -> int:
        return len(services.db.query("SELECT id FROM usage_ledger WHERE model = 'everyday'"))

    router.call("narrator", request)
    router.call("narrator", request)  # the same turn, played over
    assert booked() == 1
    router.call("narrator", request, take=2)
    assert booked() == 2
    router.call("narrator", request, take=2)  # and that played over
    assert booked() == 2


def test_a_model_cut_off_twice_gives_way_to_the_next_one(services: Services) -> None:
    first, second = Flaky("premium", cut_off=5), Flaky("dearer", cut_off=0)
    result, _ = _ask(services, {"premium": first, "dearer": second})
    assert result.model == "dearer" and first.asked == 2 and second.asked == 1


def test_the_checker_says_which_host_reasoned_and_what_to_do(services: Services) -> None:
    from paracosm.admin import doctor as doctoring

    def line() -> list[str]:
        checks = doctoring.Doctor(services, demo_library(), env={}).run()
        return [c.detail for c in checks if c.name == "hidden reasoning"]

    assert line() == []  # nothing to say when nothing happened
    _ask(services, {"premium": Flaky("premium", cut_off=1), "dearer": Flaky("dearer", 0)})
    (said,) = line()
    assert "premium at Wafer, 1 time(s)" in said and "avoid_hosts" in said
