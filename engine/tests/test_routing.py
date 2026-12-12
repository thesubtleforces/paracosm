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
    assert premium[0] == "planner:opening" and set(premium[1:]) == {"narrator:scene"}
    assert kinds(models["top"]) == ["planner:plan", "narrator:ending"]
    assert {("planner", "opening"), ("planner", "plan"), ("referee", "scene"),
            ("narrator", "scene"), ("narrator", "ending")} == set(seen)  # fmt: skip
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
