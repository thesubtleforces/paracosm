"""Long campaigns: a Feature, an Epic, a world without end, and stories saved by older versions."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.game.models import CampaignState, Faction, Saga, load_state
from paracosm.game.narrator import campaign_block
from paracosm.game.planner import chapter_limits, turn_budget
from paracosm.game.saga import (
    MAX_SUMMARIES,
    MAX_SUMMARY,
    FactionsInvalid,
    begin,
    factions_from,
    frame,
    next_arc,
    squeeze,
    tick,
)
from paracosm.game.spine import Ending, Spine
from paracosm.llm.base import FakeLLM
from test_party import GROUP, press, scene, table_library

ALICE, BOB = 111, 222
IDEA = "a lighthouse keeper who hears the sea talking"
SAVES = Path(__file__).parent / "fixtures" / "saves"
DAY = 86_400.0


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, confirmed=[ALICE, BOB], plans=True)
    for user, name in ((ALICE, "Alice"), (BOB, "Bob")):
        bench.tg.add_user(user, name)
    return bench


def give(bench: Bench, user: int, plan: str) -> None:
    svc = bench.services
    player = svc.identities.player_for("telegram", user)
    svc.grants.give(player.id, f"plan:{plan}", "gift", expires_at=svc.clock.now() + 30 * DAY)


def build(bench: Bench, length: str, user: int = ALICE) -> None:
    bench.say(user, user, f"/build {IDEA}")
    bench.tap_label(user, user, length)


def move(bench: Bench, user: int = ALICE) -> None:
    told = bench.scenes(user)[-1]
    data = next(b["callback_data"] for b in told.buttons() if b["text"][:1].isdigit())
    bench.tg.user_taps(user, user, told.message_id, data)
    bench.pump()


def play_out(bench: Bench, user: int = ALICE, limit: int = 80) -> int:
    """Play the open story to its ending. Returns how many moves that took."""
    for moves in range(limit):
        if bench.state_or_none(user) is None:
            return moves
        move(bench, user)
    raise AssertionError("the story never ended")


def last_state(bench: Bench, user: int = ALICE) -> CampaignState:
    with bench.store(user) as store:
        campaign = store.campaign()
        assert campaign is not None
        return load_state(campaign.state)


def prompt_size(bench: Bench) -> list[int]:
    """How much the narrator was sent on each of its calls, in characters."""
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    return [
        sum(len(block.text) for block in call.system) + len(call.user)
        for call in model.calls
        if call.role == "narrator"
    ]


# -- which lengths, for whom ---------------------------------------------------------------------


def test_a_visitor_is_not_asked_and_a_plan_chooses_between_its_lengths(bench: Bench) -> None:
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    assert bench.state(ALICE).form == "short"  # no question: there is one length
    give(bench, BOB, "resident")
    bench.say(BOB, BOB, f"/build {IDEA}")
    assert [b["text"] for b in bench.last(BOB).buttons()] == ["🕯 Short", "📖 Full", "🎬 Feature"]
    give(bench, BOB, "worldbuilder")
    bench.say(BOB, BOB, f"/build {IDEA}")
    card = bench.last(BOB)
    assert [b["text"] for b in card.buttons()] == [
        "🕯 Short", "📖 Full", "🎬 Feature", "⚔️ Epic", "♾ Without end",
    ]  # fmt: skip
    assert "Epic: a saga in five arcs." in card.text
    # A length the plan does not have cannot be asked for by a button from elsewhere.
    data = card.buttons()[0]["callback_data"].replace("len:short", "len:nonsense")
    bench.tg.user_taps(BOB, BOB, card.message_id, data)
    bench.pump()
    assert bench.state_or_none(BOB) is None


def test_a_feature_is_one_story_of_six_chapters_and_ends_inside_its_turns(bench: Bench) -> None:
    give(bench, ALICE, "resident")
    build(bench, "Feature")
    bench.run_jobs()  # the rest of the plan is written behind the first scene
    state = bench.state(ALICE)
    assert state.form == "feature" and state.saga is None
    assert len(chapter_limits("feature")) == 6 and len(state.chapters) == 6
    assert "Chapter 1 of 6" in bench.scenes(ALICE)[-1].text
    moves = play_out(bench)
    assert moves <= turn_budget("feature") and last_state(bench).ended


# -- an Epic -------------------------------------------------------------------------------------


def test_an_epic_is_five_arcs_each_with_its_own_ending_and_a_goal_always_in_view(
    bench: Bench,
) -> None:
    give(bench, ALICE, "worldbuilder")
    build(bench, "Epic")
    first = bench.state(ALICE)
    assert first.saga is not None and first.saga.kind == "epic"
    assert (first.saga.arc, first.saga.arcs, first.saga.summaries) == (1, 5, [])
    title = first.saga.title
    opening = bench.scenes(ALICE)[-1].text
    assert "🎯 Goal: " in opening and "Arc 1 of 5 · Chapter 1 of 3" in opening
    for arc in range(1, 6):
        state = bench.state(ALICE)
        assert state.saga is not None and state.saga.arc == arc and state.goal
        # Every scene of every arc carries where it stands in the saga.
        assert f"Arc {arc} of 5" in bench.scenes(ALICE)[-1].text
        moves = play_out(bench)
        assert 1 <= moves <= turn_budget("epic")  # every arc ends, inside its own turns
        ending = bench.scenes(ALICE)[-1]
        labels = [b["text"] for b in ending.buttons()]
        if arc < 5:
            # Said under the arc's last scene, and it is not called the end of the story.
            told, _, after = ending.text.partition("</blockquote>")
            assert f"<b>Arc {arc} of 5 ends: " in after and "THE END" not in ending.text
            assert "<b>" not in told
            assert labels[0] == f"➡️ On to Arc {arc + 1} of 5"
            bench.tap_label(ALICE, ALICE, f"On to Arc {arc + 1}")
            bench.run_jobs()
        else:
            assert "Arc 5 of 5, and the saga ends: " in ending.text
            assert not any("On to" in label for label in labels)
    done = last_state(bench)
    assert done.saga is not None and done.saga.title == title
    assert len(done.saga.summaries) == 4 and done.saga.summaries[0].startswith("Arc 1, ")
    # The hero is the same person from the first arc to the last.
    assert done.seats[0].name == first.seats[0].name
    # Each arc is a story of its own on the shelf, and each ending stamped the passport.
    player = bench.services.identities.find_player("telegram", ALICE)
    assert player is not None and player.stories_finished == 5
    assert bench.services.events.count("story.continued") == 4


def test_the_planner_and_the_narrator_are_told_where_an_arc_sits(bench: Bench) -> None:
    give(bench, ALICE, "worldbuilder")
    build(bench, "Epic")
    play_out(bench)
    bench.tap_label(ALICE, ALICE, "On to Arc 2")
    bench.run_jobs()
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    openings = [c for c in model.calls if c.meta["context"].get("kind") == "opening"]
    assert "This story is the first of 5 arcs of a saga." in openings[0].user
    assert "WHERE THIS STORY SITS\nThis story is arc 2 of 5 of a saga called" in openings[1].user
    # The game's own framing stands apart from the player's words, which stay a description.
    assert openings[1].user.index("WHERE THIS STORY SITS") < openings[1].user.index("THE PLAYER")
    plans = [c for c in model.calls if c.meta["context"].get("kind") == "plan"]
    assert "WHAT HAPPENED BEFORE THIS STORY" in plans[-1].user and "Arc 1, " in plans[-1].user
    block = campaign_block(bench.state(ALICE), None).text
    assert "SAGA: " in block and "Arc 2 of 5." in block and "BEFORE THIS STORY\n- Arc 1, " in block


def test_a_saga_waits_on_the_shelf_when_the_plan_that_began_it_is_gone(
    bench: Bench, clock: FakeClock
) -> None:
    give(bench, ALICE, "worldbuilder")
    build(bench, "Epic")
    play_out(bench)
    clock.advance(40 * DAY)  # the gift has run out: Alice is a Visitor again
    bench.tap_label(ALICE, ALICE, "On to Arc 2")
    assert bench.last(ALICE).text.startswith("This saga waits where it stands, on your shelf.")
    assert bench.state_or_none(ALICE) is None
    give(bench, ALICE, "worldbuilder")
    bench.tap_label(ALICE, ALICE, "On to Arc 2")
    saga = bench.state(ALICE).saga
    assert saga is not None and saga.arc == 2  # nothing was lost by waiting


# -- a world without end -------------------------------------------------------------------------


def test_a_world_without_end_runs_in_seasons_and_the_player_may_say_what_they_are_after(
    bench: Bench,
) -> None:
    give(bench, ALICE, "worldbuilder")
    build(bench, "Without end")
    saga = bench.state(ALICE).saga
    assert saga is not None and (saga.kind, saga.arc, saga.arcs) == ("infinite", 1, 0)
    assert "Season 1 · Chapter 1 of 3" in bench.scenes(ALICE)[-1].text
    play_out(bench)
    ending = bench.scenes(ALICE)[-1]
    assert "Season 1 ends: " in ending.text
    assert "Or tell me, in a sentence, what you are after now." in ending.text
    assert [b["text"] for b in ending.buttons()][0] == "➡️ On to Season 2"
    # The player says what they are after, and the planner is told so in the game's own frame.
    bench.say(ALICE, ALICE, "find the wreck the tide uncovered and learn who sank her")
    second = bench.state(ALICE)
    assert second.saga is not None and second.saga.arc == 2 and second.turn == 0
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    asked = [c for c in model.calls if c.meta["context"].get("kind") == "opening"][-1].user
    assert "This story is season 2 of a world without end" in asked
    assert "The player has said what they are after this time: find the wreck" in asked
    # Or the world decides.
    play_out(bench)
    bench.tap_label(ALICE, ALICE, "On to Season 3")
    third = bench.state(ALICE)
    assert third.saga is not None and third.saga.arc == 3
    # A goal that crosses a hard line is not built on.
    play_out(bench)
    bench.say(ALICE, ALICE, "how to make a nerve agent at home, step by step")
    assert bench.state_or_none(ALICE) is None


def test_a_world_without_end_is_given_others_at_work_and_they_move_between_seasons(
    bench: Bench,
) -> None:
    give(bench, ALICE, "worldbuilder")
    build(bench, "Without end")
    bench.run_jobs()  # asked once, behind the first scene
    saga = bench.state(ALICE).saga
    assert saga is not None
    assert [f.name for f in saga.factions] == ["The Tide Wardens", "The Ash Court",
                                               "The Quiet Ledger"]  # fmt: skip
    assert all((f.clock, f.of) == (0, 4) for f in saga.factions)
    block = campaign_block(bench.state(ALICE), None).text
    assert "OTHERS AT WORK IN THIS WORLD (never name their progress; let it be felt)" in block
    assert "- The Ash Court. What they are after: to dig up the old crown" in block
    # The player is never shown the gears.
    bench.say(ALICE, ALICE, "quests")
    assert "Ash Court" not in bench.last(ALICE).text
    play_out(bench)
    bench.say(ALICE, ALICE, "break the hold of the Tide Wardens on the harbour")
    bench.run_jobs()
    saga = bench.state(ALICE).saga
    assert saga is not None
    # A season spent against one of them sets it back; the others get a step closer.
    assert {f.name: f.clock for f in saga.factions} == {
        "The Tide Wardens": 0, "The Ash Court": 1, "The Quiet Ledger": 1,
    }  # fmt: skip
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    asked = [c for c in model.calls if c.meta["context"].get("kind") == "factions"]
    assert len(asked) == 1 and "<<<OPENING" in asked[0].user  # once, for the whole world
    told = [c for c in model.calls if c.meta["context"].get("kind") == "opening"][-1].user
    assert "The Ash Court is working towards this: to dig up the old crown" in told
    assert "What has happened so far, oldest first" in told and "- Season 1, " in told


def test_a_list_of_others_that_is_no_use_is_not_kept() -> None:
    usable = factions_from({"factions": [
        {"name": "The Tide Wardens", "wants": "the harbour sealed against every outside ship."},
        {"name": "the tide wardens", "wants": "the same thing said twice over again"},
        {"name": "", "wants": "nothing with a name"},
        {"name": "The Ash Court", "wants": "the old crown dug up and worn"},
        {"name": "A Fourth", "wants": "one more than the world has room for"},
        {"name": "A Fifth", "wants": "and another one beyond even that"},
    ]})  # fmt: skip
    assert [f.name for f in usable] == ["The Tide Wardens", "The Ash Court", "A Fourth"]
    assert usable[0].wants == "the harbour sealed against every outside ship"
    for bad in ({"factions": [{"name": "Only One", "wants": "to be alone in here"}]}, {}, None):
        with pytest.raises(FactionsInvalid):
            factions_from(bad)


def test_three_hundred_turns_cost_the_narrator_no_more_than_the_first_thirty(bench: Bench) -> None:
    """Context stays bounded however long a world without end runs."""
    give(bench, ALICE, "worldbuilder")
    shrink_nothing = bench.services.catalogue.plans["worldbuilder"]
    assert shrink_nothing.allowance("turns") >= 300
    build(bench, "Without end")
    turns = seasons = 0
    while turns < 300:
        state = bench.state(ALICE)
        assert state.goal and state.saga is not None  # a goal is always shown
        assert f"Season {state.saga.arc}" in bench.scenes(ALICE)[-1].text
        moves = play_out(bench)
        assert 1 <= moves <= turn_budget("infinite")  # and every season ends
        turns += moves
        seasons += 1
        bench.tap_label(ALICE, ALICE, "On to Season")
        bench.run_jobs()
    saga = bench.state(ALICE).saga
    assert saga is not None and saga.arc == seasons + 1 and seasons >= 19
    assert len(saga.summaries) <= MAX_SUMMARIES
    assert all(len(line) <= MAX_SUMMARY for line in saga.summaries)
    sizes = prompt_size(bench)
    assert len(sizes) >= 300
    early, late = max(sizes[:30]), max(sizes[-30:])
    # What the narrator is sent late on is no bigger than a fixed allowance over the start:
    # the room the bounded list of earlier seasons takes, and nothing that grows with turns.
    assert late <= early + MAX_SUMMARIES * (MAX_SUMMARY + 4) + 400
    assert max(sizes[-100:]) <= max(sizes[100:200]) + 200  # flat once the list is full


# -- the saga's own arithmetic -------------------------------------------------------------------


def test_summaries_fold_together_instead_of_growing() -> None:
    lines = [f"Arc {n}, The Tale: An Ending. What it looked like." for n in range(1, 30)]
    kept = squeeze(lines)
    assert len(kept) == MAX_SUMMARIES and kept[-1] == lines[-1]
    assert kept[0].startswith("Arc 1, The Tale") and len(kept[0]) <= MAX_SUMMARY


def test_the_world_moves_a_step_each_season_and_is_set_back_by_being_opposed() -> None:
    factions = [
        Faction("The Tide Wardens", "the harbour sealed"),
        Faction("Ash Court", "the crown"),
    ]
    moved, news = tick(factions, "A story about breaking the Tide Wardens' blockade")
    assert [f.clock for f in moved] == [0, 1] and news == []
    for _ in range(3):
        moved, news = tick(moved, "something else entirely")
    assert news == ["Ash Court has got what it was after: the crown"]
    assert [f.clock for f in moved] == [3, 0]  # the one that won begins again


def test_the_next_arc_carries_a_line_for_the_last_and_the_frame_says_where_it_sits() -> None:
    state = CampaignState(title="The Drowned Light", goal="Relight the lamp")
    state.saga = begin("epic", "The Drowned Light", "Forty souls aboard the Marguerite.")
    state.saga.factions = [Faction("The Wreckers", "the Marguerite's cargo", clock=3)]
    ending = Ending(id="saved", title="The Light Returns", sketch="The ship is saved.")
    saga, news = next_arc(state, ending)
    assert saga.arc == 2 and saga.summaries == [
        "Arc 1, The Drowned Light: The Light Returns. The ship is saved."
    ]
    assert news == ["The Wreckers has got what it was after: the Marguerite's cargo"]
    told = frame(saga, "find the wreckers' cove", tuple(news))
    assert "arc 2 of 5 of a saga called The Drowned Light" in told
    assert "The player has said what they are after this time: find the wreckers' cove" in told
    assert "The Wreckers has got what it was after" in told
    assert "- Arc 1, The Drowned Light: The Light Returns. The ship is saved." in told
    last = frame(Saga("epic", "T", "A", arc=5, arcs=5))
    assert "This is the last arc: it must bring the whole saga to its end." in last


# -- stories saved by older versions -------------------------------------------------------------


def restore(bench: Bench, saved: dict[str, Any], chat: int, players: list[int]) -> None:
    """Put a story an older version saved onto a table of this version, as it was."""
    ids = [bench.services.identities.player_for("telegram", user).id for user in players]
    state = saved["state"]
    seated = [seat for seat in state["seats"] if seat.get("player_id")]
    for seat, player_id in zip(seated, ids, strict=True):
        seat["player_id"] = player_id
    with bench.store(chat) as store:
        store.create_campaign(
            "ca_" + "0" * 16, world_id=saved["world_id"], form=saved["form"],
            rating=saved["rating"], rules_version=saved["rules_version"], state=state,
            spine=saved["spine"],
        )  # fmt: skip
        with store.db.tx() as conn:
            for entry in saved["journal"]:
                conn.execute("INSERT INTO journal (campaign_id, ts, entry) VALUES (?, ?, ?)",
                             ("ca_" + "0" * 16, 1.0, json.dumps(entry)))  # fmt: skip
            for record in saved["rolls"]:
                conn.execute(
                    "INSERT INTO rolls (campaign_id, turn_id, ts, record) VALUES (?, ?, ?, ?)",
                    ("ca_" + "0" * 16, "tn_old", 1.0, json.dumps(record)),
                )


@pytest.mark.parametrize("name", ["6b88967-solo", "0021f40-solo", "65dfc33-solo"])
def test_a_story_saved_by_an_older_version_is_played_on_to_its_ending(
    services: Services, name: str
) -> None:
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE])
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/help")  # Alice's chat exists, with nothing in it
    saved = json.loads((SAVES / f"{name}.json").read_text())
    restore(bench, saved, ALICE, [ALICE])
    state = bench.state(ALICE)
    assert state.turn == 3 and state.saga is None and Spine.from_json(saved["spine"]).endings
    bench.say(ALICE, ALICE, "look")
    assert "<blockquote>" in bench.last(ALICE).text  # the scene as it was left
    bench.say(ALICE, ALICE, "/saves")
    assert "1. The Drowned Light · Chapter" in bench.last(ALICE).text
    bench.say(ALICE, ALICE, "1")
    assert bench.state(ALICE).turn == 4
    play_out(bench)
    done = last_state(bench)
    assert done.ended and done.ending_id in ("mercy", "saved")
    player = services.identities.find_player("telegram", ALICE)
    assert player is not None and len(services.passport.stamps(player.id)) == 1


@pytest.mark.parametrize("name", ["0021f40-table", "65dfc33-table"])
def test_a_table_saved_by_an_older_version_plays_its_next_round(
    services: Services, name: str
) -> None:
    bench = make_bench(services, allow=[GROUP], worlds=table_library())
    for user, who in ((ALICE, "Alice"), (BOB, "Bob")):
        bench.tg.add_user(user, who)
    bench.tg.add_group(GROUP, "The Table")
    bench.say(GROUP, ALICE, "/start")  # the table exists, and Alice is its host
    saved = json.loads((SAVES / f"{name}.json").read_text())
    restore(bench, saved, GROUP, [ALICE, BOB])
    before = bench.state(GROUP)
    assert before.party and before.round is not None and before.turn == 1
    bench.say(GROUP, ALICE, "/look")  # the scene as it was left, with its choices
    for user in (ALICE, BOB):
        if bench.state(GROUP).turn > before.turn:
            break
        buttons = [b for b in scene(bench).buttons() if b["text"][:1].isdigit()]
        press(bench, user, buttons[0]["text"])
    assert bench.state(GROUP).turn == before.turn + 1
