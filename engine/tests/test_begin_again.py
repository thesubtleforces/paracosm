"""A tap that carries something across it: an idea for a world, or a story being carried on.

Found by a cold read of 23 December. Two things could be lost at such a tap. The idea,
when the game stopped while the world was being written: the idea had been forgotten
before the story existed. And the story being carried on, when the terms had changed since
the player last agreed to them: the tap that agreed again began a new world in its place.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.core.engine import PENDING_GOAL
from paracosm.core.heroes import PENDING_AS
from paracosm.core.outcome import PENDING_PROMPT
from paracosm.llm.base import FakeLLM, LLMResult, Usage
from test_sagas import give, play_out

ALICE = 111
KEEPER = "a retired lighthouse keeper with a bad knee and a long memory"
IDEA = "a night ferry that carries the dead across a harbour, and one passenger who is not"
AIM = "find the wreck the tide uncovered and learn who sank her"


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("long_stories", True)
    yield services
    services.close()


def a_bench(svc: Services, *, confirmed: bool = True) -> Bench:
    bench = make_bench(
        svc, confirmed=[ALICE] if confirmed else [], plans=True, dice=FixedDice([15] * 4000)
    )
    bench.tg.add_user(ALICE, "Alice")
    return bench


class Stopped(BaseException):
    """The process, gone in the middle of a turn."""


def openings(bench: Bench) -> int:
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    return len([call for call in model.calls if call.schema_name == "opening"])


def kept(bench: Bench) -> dict[str, Any]:
    with bench.store(ALICE) as store:
        return {key: store.meta_get(key) for key in (PENDING_PROMPT, PENDING_AS, PENDING_GOAL)}


@pytest.mark.parametrize("through", ["who they will be", "how long", "I am 18 or over"])
@pytest.mark.parametrize("stopped", ["while the opening was being written", "once it was made"])
def test_a_world_begun_by_a_tap_is_still_begun_when_the_game_comes_back(
    svc: Services, through: str, stopped: str
) -> None:
    """Every card that holds an idea for one more tap. A world described in one message
    came back whole; one begun by the tap on such a card did not."""
    bench = a_bench(svc, confirmed=through != "I am 18 or over")
    if through == "who they will be":
        bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    if through == "how long":
        give(bench, ALICE, "resident")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    card = bench.last(ALICE)
    assert card.buttons() and kept(bench)[PENDING_PROMPT] == IDEA
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    plan = model.handlers["planner"]

    def dies(request: Any) -> Any:
        if request.schema_name == "opening":
            raise Stopped("while the writer was working")
        return plan(request)

    def dies_at(step: str) -> None:
        if step == "played":
            raise Stopped(step)

    if stopped.startswith("while"):
        model.on("planner", dies)
    else:
        bench.engine.checkpoint = dies_at  # type: ignore[method-assign]
    bench.tg.user_taps(ALICE, ALICE, card.message_id, card.buttons()[0]["callback_data"])
    bench.poller.poll_once(timeout=0)
    assert svc.queues.join(timeout=20)
    assert bench.state_or_none(ALICE) is None or stopped.startswith("once")
    before = openings(bench)

    revived = bench.restart(dice=FixedDice([15] * 4000))
    revived.engine.recover()
    revived.poller.replay_pending()
    revived.pump(jobs=False)
    state = revived.state(ALICE)
    assert state.title and state.turn == 0
    # The first scene is shown, with its choices, and what follows it was done once: the
    # plan is asked for, and the story is counted as begun.
    assert revived.scenes(ALICE)[-1].buttons() and revived.last(ALICE).text.startswith("🎯")
    jobs = [row["status"] for row in svc.db.query("SELECT status FROM jobs WHERE kind = 'plan'")]
    assert jobs == ["pending"]
    assert svc.events.count("story.started") == 1
    # An opening that was written before the stop is not paid for twice.
    assert openings(revived) == (0 if stopped.startswith("once") else 1) and before <= 1
    if through == "who they will be":
        assert state.seats[0].name == revived.engine.heroes.own(state.seats[0].player_id).name
    # And the idea is spent: nothing is left for a later tap to build again.
    assert kept(revived) == {PENDING_PROMPT: None, PENDING_AS: None, PENDING_GOAL: None}


@pytest.mark.parametrize("how", ["unusable", "refused", "another's work"])
def test_a_world_that_could_not_be_written_leaves_no_idea_behind(svc: Services, how: str) -> None:
    """The idea is kept until its story exists, and no longer than that: a writer that
    fails, one that will not, or a work whose owner has asked not to be built on."""
    bench = a_bench(svc)
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    plan = model.handlers["planner"]
    svc.blocklist.add("Firefly")

    def opening(request: Any) -> Any:
        if request.schema_name != "opening":
            return plan(request)
        if how == "unusable":
            return {"nothing": "usable"}
        if how == "refused":
            return LLMResult(text="", data=None, model="fake", usage=Usage(1, 1), cost_usd=0.0,
                             latency_ms=1, stop_reason="refusal")  # fmt: skip
        return {**plan(request), "inspired_by": "Firefly (the TV series)"}

    model.on("planner", opening)
    bench.tap_label(ALICE, ALICE, "Someone of this world")
    assert bench.state_or_none(ALICE) is None
    assert kept(bench) == {PENDING_PROMPT: None, PENDING_AS: None, PENDING_GOAL: None}


def terms_change(bench: Bench) -> None:
    player = bench.services.identities.find_player("telegram", ALICE)
    assert player is not None
    bench.services.identities.confirm_age(player.id, "the-terms-before-these")


def test_a_story_carried_on_after_the_terms_changed_is_still_that_story(svc: Services) -> None:
    """One tap to agree again, and the same hero goes on. It used to begin a new world
    from the sequel's own instructions: asked who to be, counted as built, another hero."""
    bench = a_bench(svc)
    give(bench, ALICE, "resident")
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    bench.tap_label(ALICE, ALICE, "Someone of this world")
    bench.tap_label(ALICE, ALICE, "Full")
    first = bench.state(ALICE)
    play_out(bench)
    built = svc.db.scalar("SELECT COALESCE(SUM(n), 0) FROM allowance_use WHERE what = 'build'")
    terms_change(bench)
    bench.tap_label(ALICE, ALICE, "Continue")
    card = bench.last(ALICE)
    assert f"{first.title} goes on from where it ended." in card.text
    assert card.text.endswith(svc.strings.t("lobby.adults"))
    assert [b["text"] for b in card.buttons()] == ["▶️ Begin (I am 18 or over)"]
    assert bench.state_or_none(ALICE) is None and kept(bench)[PENDING_PROMPT] is None
    bench.tap(ALICE, ALICE, 0)
    sequel = bench.state(ALICE)
    assert sequel.seats[0].name == first.seats[0].name and sequel.title
    assert svc.events.count("story.continued") == 1
    assert built == svc.db.scalar(
        "SELECT COALESCE(SUM(n), 0) FROM allowance_use WHERE what = 'build'"
    )
    player = svc.identities.find_player("telegram", ALICE)
    assert player is not None and player.terms_version == svc.config.terms_version


def test_a_sagas_next_part_after_the_terms_changed_is_still_the_saga(svc: Services) -> None:
    bench = a_bench(svc)
    give(bench, ALICE, "worldbuilder")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    bench.tap_label(ALICE, ALICE, "Without end")
    first = bench.state(ALICE)
    play_out(bench)
    terms_change(bench)
    # What they say they are after is kept across the tap that agrees again.
    bench.say(ALICE, ALICE, AIM)
    card = bench.last(ALICE)
    assert [b["text"] for b in card.buttons()] == ["▶️ Begin (I am 18 or over)"]
    assert "goes on from where it ended." in card.text and kept(bench)[PENDING_GOAL] == AIM
    bench.tap(ALICE, ALICE, 0)
    second = bench.state(ALICE)
    assert second.saga is not None and second.saga.arc == 2 and second.turn == 0
    assert second.seats[0].name == first.seats[0].name
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    asked = [c for c in model.calls if c.schema_name == "opening"][-1].user
    assert f"The player has said what they are after this time: {AIM[:20]}" in asked
    assert kept(bench)[PENDING_GOAL] is None
    # By the button, the world decides: the same card, and the same saga after it.
    play_out(bench)
    terms_change(bench)
    bench.tap_label(ALICE, ALICE, "On to Season 3")
    assert kept(bench)[PENDING_GOAL] is None
    bench.tap(ALICE, ALICE, 0)
    third = bench.state(ALICE)
    assert third.saga is not None and third.saga.arc == 3
