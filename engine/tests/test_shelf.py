"""The shelf: coming back to a story, branching it, taking a copy, and deleting one."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.llm.base import FakeLLM, LLMError, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_planner, fake_referee
from paracosm.store.sqlite_util import Database
from paracosm.store.tables import _V1, TableStore, table_folder
from test_party import GROUP, begin, press, scene, table_library

ALICE, BOB, CARA = 111, 222, 333
IDEA = "a lighthouse keeper who hears the sea talking"


@pytest.fixture
def bench(services: Services) -> Bench:
    bench = make_bench(services, allow=[ALICE, BOB, GROUP], confirmed=[ALICE])
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara")):
        bench.tg.add_user(user, name)
    return bench


def start(bench: Bench, user: int = ALICE) -> None:
    bench.say(user, user, "/start")
    bench.tap_label(user, user, "The Drowned Light")


def move(bench: Bench, user: int = ALICE) -> None:
    """Tap the first choice under the newest scene, whatever cards have come since."""
    told = bench.scenes(user)[-1]
    data = next(b["callback_data"] for b in told.buttons() if b["text"][:1].isdigit())
    bench.tg.user_taps(user, user, told.message_id, data)
    bench.pump()


def play(bench: Bench, turns: int, user: int = ALICE) -> None:
    for _ in range(turns):
        move(bench, user)


def play_out(bench: Bench, user: int = ALICE) -> None:
    for _ in range(60):
        if bench.state_or_none(user) is None:
            return
        move(bench, user)
    raise AssertionError("the story never ended")


def campaign_id(bench: Bench, chat: int = ALICE) -> str:
    with bench.store(chat) as store:
        campaign = store.campaign()
        assert campaign is not None
        return campaign.id


def labels(bench: Bench, chat: int = ALICE) -> list[str]:
    return [b["text"] for b in bench.last(chat).buttons()]


# -- putting a story aside and coming back --------------------------------------------------------


def test_a_story_put_aside_is_kept_and_comes_back_where_it_was(bench: Bench) -> None:
    start(bench)
    play(bench, 2)
    first = campaign_id(bench)
    chapter = bench.state(ALICE).chapter + 1
    old_scene = bench.scenes(ALICE)[-1]
    bench.say(ALICE, ALICE, "/new")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    second_title = bench.state(ALICE).title
    play(bench, 1)

    bench.say(ALICE, ALICE, "/saves")
    shelf = bench.last(ALICE)
    assert shelf.text.startswith("📚 Your stories\n\nStill open\n")
    lines = shelf.text.splitlines()
    assert lines[3].startswith(f"  1. {second_title} · ") and lines[3].endswith("▶ open now")
    assert lines[4].startswith(f"  2. The Drowned Light · Chapter {chapter} of 3 · ")
    assert lines[4].endswith("· today")
    assert labels(bench) == [f"📖 1. {second_title}", "📖 2. The Drowned Light"]

    bench.tap(ALICE, ALICE, 1)
    card = bench.last(ALICE)
    assert card.text.startswith(f"📖 The Drowned Light\nChapter {chapter} of 3")
    assert "Goal: Relight the lamp" in card.text and "Previously: " in card.text
    assert labels(bench) == [
        "▶️ Come back to it", "🌿 Branch it: try another way", "📜 Take a copy (a text file)",
        "🗑 Delete it", "📚 Back to the shelf",
    ]  # fmt: skip
    bench.tap(ALICE, ALICE, 0)
    back = bench.scenes(ALICE)[-1]
    assert "Back to The Drowned Light. Here is where you left it." in back.text
    assert campaign_id(bench) == first and bench.state(ALICE).turn == 2
    # The scene's own choices work again, from the new message and from the old one.
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 3
    bench.say(ALICE, ALICE, "/saves")
    assert bench.last(ALICE).text.splitlines()[3].startswith("  1. The Drowned Light")
    assert old_scene.message_id < back.message_id


def test_buttons_of_the_story_that_was_put_aside_do_nothing_to_the_one_now_open(
    bench: Bench,
) -> None:
    start(bench)
    play(bench, 1)
    stale = bench.scenes(ALICE)[-1]
    data = next(b["callback_data"] for b in stale.buttons() if "callback_data" in b)
    bench.say(ALICE, ALICE, "/new")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    before = bench.state(ALICE)
    bench.tg.user_taps(ALICE, ALICE, stale.message_id, data)
    bench.pump()
    after = bench.state(ALICE)
    assert after.turn == before.turn and after.title == before.title


def test_a_visitor_moves_between_one_story_at_a_time(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')  # the doors open: nobody is on the pilot's plan
    services = build_services(load_config(path, home=home), clock)
    bench = make_bench(services, confirmed=[ALICE], plans=True)
    bench.tg.add_user(ALICE, "Alice")
    start(bench)
    play(bench, 2)
    bench.say(ALICE, ALICE, "/new")
    start(bench)  # a second story, with the first unfinished
    bench.say(ALICE, ALICE, "/saves")
    lines = bench.last(ALICE).text.splitlines()
    assert lines[3].endswith("▶ open now") and lines[4].endswith("🔒")
    bench.tap(ALICE, ALICE, 1)
    card = bench.last(ALICE)
    assert "This one is kept for you, closed. Your plan keeps 1 unfinished at a time" in card.text
    assert "▶️ Come back to it" not in labels(bench)
    delete = next(b for b in card.buttons() if "Delete" in b["text"])["callback_data"]
    older = delete.split(":")[-1]
    # Asking for it by a button the card does not show is answered the same way.
    bench.tg.user_taps(ALICE, ALICE, card.message_id, delete.replace("sv:d:", "sv:r:"))
    bench.pump()
    assert bench.last(ALICE).text.startswith("This one is kept for you, closed.")
    with bench.store(ALICE) as store:
        assert store.active_campaign_id() != older
    # Finishing the open story opens the older one again. Nothing was lost.
    play_out(bench)
    bench.say(ALICE, ALICE, "/saves")
    bench.tap_label(ALICE, ALICE, "1. The Drowned Light")
    assert "▶️ Come back to it" in labels(bench)
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 2 and campaign_id(bench) == older
    # Branching is a plan's.
    bench.say(ALICE, ALICE, "/saves")
    bench.tap(ALICE, ALICE, 0)
    bench.tap_label(ALICE, ALICE, "Branch it")
    assert bench.last(ALICE).text == "Branching a story comes with a plan. /plans shows them."
    services.close()


# -- a second copy -------------------------------------------------------------------------------


def test_a_branch_is_a_second_copy_and_the_original_stays_as_it_was(bench: Bench) -> None:
    start(bench)
    play(bench, 2)
    original = campaign_id(bench)
    with bench.store(ALICE) as store:
        journal, rolls = store.journal_count(original), len(store.roll_log(original))
    bench.say(ALICE, ALICE, "/saves")
    bench.tap(ALICE, ALICE, 0)
    bench.tap_label(ALICE, ALICE, "Branch it")
    branch = campaign_id(bench)
    assert branch != original
    assert "A second copy: The Drowned Light (branch)." in bench.scenes(ALICE)[-1].text
    assert bench.state(ALICE).title == "The Drowned Light (branch)"
    assert bench.state(ALICE).turn == 2
    with bench.store(ALICE) as store:
        assert store.journal_count(branch) == journal and len(store.roll_log(branch)) == rolls
    play(bench, 2)  # the branch goes its own way
    with bench.store(ALICE) as store:
        kept = store.campaign(original)
        assert kept is not None and kept.state["turn"] == 2
        assert kept.state["title"] == "The Drowned Light"
        assert store.journal_count(original) == journal
        assert store.journal_count(branch) == journal + 2
    bench.say(ALICE, ALICE, "/saves")
    lines = bench.last(ALICE).text.splitlines()
    assert lines[3].startswith("  1. The Drowned Light (branch)")
    assert lines[4].startswith("  2. The Drowned Light ·")


def test_dice_that_are_waiting_for_their_scene_wait_with_their_story(services: Services) -> None:
    """A bad roll cannot be escaped by putting the story aside, or by branching it."""
    attempts = {"n": 0}

    def flaky(request: LLMRequest) -> dict[str, Any]:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise LLMError("server", "overloaded")
        return fake_narrator(request)

    model = FakeLLM({"narrator": flaky, "referee": fake_referee, "planner": fake_planner})
    dice = FixedDice([3, 20, 20, 20])  # a 3 fails; any second roll would be a natural 20
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE], models={"fake": model},
                       dice=dice)  # fmt: skip
    bench.tg.add_user(ALICE, "Alice")
    start(bench)
    bench.tap(ALICE, ALICE, 1)  # "Search the keeper's quarters": the die shows 3
    assert "tap Try again" in bench.last(ALICE).text
    first = campaign_id(bench)
    bench.say(ALICE, ALICE, "/new")
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    play(bench, 1)  # another story is played in between
    rolled = len(dice.rolled)
    bench.say(ALICE, ALICE, "/saves")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    bench.tap_label(ALICE, ALICE, "Branch it")
    bench.say(ALICE, ALICE, "1")  # in the copy, the player tries the climb instead
    told = bench.scenes(ALICE)[-1]
    assert "Search the keeper's quarters: needed 9, rolled 3. It fails" in told.text  # as rolled
    assert len(dice.rolled) == rolled, "branching bought a second roll"
    # And the original still holds the same dice.
    bench.say(ALICE, ALICE, "/saves")
    bench.tap_label(ALICE, ALICE, "2. The Drowned Light")
    bench.tap_label(ALICE, ALICE, "Come back to it")
    assert campaign_id(bench) == first
    bench.say(ALICE, ALICE, "1")
    assert (
        "Search the keeper's quarters: needed 9, rolled 3. It fails" in bench.scenes(ALICE)[-1].text
    )
    assert len(dice.rolled) == rolled, "coming back bought a second roll"


# -- taking a copy -------------------------------------------------------------------------------


def test_taking_a_copy_sends_the_whole_story_as_a_text_file(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    bench.say(ALICE, ALICE, "/saves")
    assert "Finished\n  1. The Drowned Light · " in bench.last(ALICE).text
    bench.tap(ALICE, ALICE, 0)
    card = bench.last(ALICE)
    assert "Ended with “" in card.text
    assert labels(bench) == ["📜 Take a copy (a text file)", "🗑 Delete it", "📚 Back to the shelf"]
    bench.tap(ALICE, ALICE, 0)
    sent = bench.last(ALICE)
    assert sent.media == "document:upload:the-drowned-light.txt"
    assert sent.text.startswith("The Drowned Light: what happened turn by turn")
    name, data = bench.tg.documents[sent.message_id]
    words = data.decode("utf-8")
    turns = bench.services.events.recent("story.ended")[0]["props"]["turns"]
    assert name == "the-drowned-light.txt" and words.startswith("THE DROWNED LIGHT\n")
    assert f"{turns} turns." in words and "Goal: Relight the lamp" in words
    assert "Played: Mira Voss, the keeper's apprentice" in words
    assert "HOW IT WENT" in words and f"\n{turns:>3}. " in words and "\n  1. " in words
    assert "HOW IT ENDED: " in words and "% chance · needed " in words and "in full: " in words
    assert words.rstrip().endswith("The story is yours.")
    # Asked for once, sent once.
    assert bench.run_jobs() == 0
    assert len(bench.tg.documents) == 1


def test_a_story_still_open_can_be_taken_away_as_it_stands(bench: Bench) -> None:
    start(bench)
    play(bench, 2)
    bench.say(ALICE, ALICE, "/saves")
    bench.tap(ALICE, ALICE, 0)
    bench.tap_label(ALICE, ALICE, "Take a copy")
    _, data = bench.tg.documents[bench.last(ALICE).message_id]
    words = data.decode("utf-8")
    chapter = bench.state(ALICE).chapter + 1
    assert f"NOT FINISHED: it stands in chapter {chapter} of 3." in words and "\n  2. " in words
    assert bench.state(ALICE).turn == 2  # and it is still there to play


# -- deleting one --------------------------------------------------------------------------------


def test_deleting_one_story_takes_it_and_nothing_else(bench: Bench) -> None:
    start(bench)
    play_out(bench)  # a finished one, with its stamp
    finished = [c.id for c in _campaigns(bench)][0]
    bench.say(ALICE, ALICE, f"/build {IDEA}")
    play(bench, 2)
    custom = campaign_id(bench)
    title = bench.state(ALICE).title
    with bench.store(ALICE) as store:
        assert store.journal_count(custom) > 0 and store.meta_get(f"brief:{custom}")

    bench.say(ALICE, ALICE, "/saves")
    bench.tap(ALICE, ALICE, 0)
    bench.tap_label(ALICE, ALICE, "Delete it")
    ask = bench.last(ALICE)
    assert ask.text.startswith(f"Delete “{title}”?") and "cannot be brought back" in ask.text
    assert labels(bench) == ["🗑 Delete it", "📚 Keep it"]
    bench.tap(ALICE, ALICE, 1)  # no
    assert bench.state(ALICE).turn == 2
    bench.tap_label(ALICE, ALICE, "Delete it")
    bench.tap(ALICE, ALICE, 0)  # yes
    after = bench.last(ALICE)
    assert after.text.startswith(f"Deleted “{title}”.") and "1. The Drowned Light" in after.text
    assert title not in after.text.split("\n", 1)[1]
    assert bench.state_or_none(ALICE) is None

    with bench.store(ALICE) as store:
        gone = store.campaign(custom)
        assert gone is not None and gone.status == "deleted"
        assert gone.state == {} and gone.spine is None
        assert store.journal_count(custom) == 0 and store.roll_log(custom) == []
        assert store.meta_get(f"brief:{custom}") is None and store.active_campaign_id() is None
        kept = store.campaign(finished)
        assert kept is not None and kept.state["title"] == "The Drowned Light"
        assert store.journal_count(finished) > 0
        said = store.db.query(
            "SELECT action, reply FROM turns WHERE campaign_id = ? AND phase = 'delivered' "
            "AND reply IS NOT NULL",
            (custom,),
        )
        # What was said in its turns is gone; only the turn that deleted it has words.
        assert all("Deleted" in str(row["reply"]) for row in said) and len(said) <= 1
        # The journal of a story that is not being deleted still cannot be touched.
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            store.db.execute("DELETE FROM journal WHERE campaign_id = ?", (finished,))
    player = bench.services.identities.find_player("telegram", ALICE)
    assert player is not None and len(bench.services.passport.stamps(player.id)) == 1
    # The last story on the shelf.
    bench.say(ALICE, ALICE, "/saves")
    bench.tap(ALICE, ALICE, 0)
    bench.tap_label(ALICE, ALICE, "Delete it")
    bench.tap(ALICE, ALICE, 0)
    assert bench.last(ALICE).text == "Deleted “The Drowned Light”. The shelf is empty now."
    bench.say(ALICE, ALICE, "/saves")
    assert bench.last(ALICE).text.startswith("Nothing on the shelf yet.")


def _campaigns(bench: Bench, chat: int = ALICE) -> list[Any]:
    with bench.store(chat) as store:
        return store.campaigns()


def test_a_table_made_before_this_gains_the_way_to_delete_one_story(
    services: Services, tmp_path: Path
) -> None:
    home = tmp_path / "old"
    table_id = "tb_" + "0" * 16
    folder = table_folder(home, table_id)
    folder.mkdir(parents=True)
    old = Database(folder / "table.db", [(1, _V1)])
    assert old.schema_version() == 1
    with old.tx() as conn:
        conn.execute(
            "INSERT INTO campaigns (id, created_at, updated_at, world_id, form, rating, "
            "rules_version, state) VALUES ('c_old', 1, 1, 'w', 'short', 'PG-13', 1, '{}')"
        )
        conn.execute("INSERT INTO journal (campaign_id, ts, entry) VALUES ('c_old', 1, '{}')")
        conn.execute("INSERT INTO meta (key, value) VALUES ('table_id', ?)", (table_id,))
    old.close()
    with TableStore(home, table_id, services.clock) as store:
        assert store.db.schema_version() == 2 and store.journal_count("c_old") == 1
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            store.db.execute("DELETE FROM journal")
        store.delete_campaign("c_old")
        assert store.journal_count("c_old") == 0


# -- at a table ----------------------------------------------------------------------------------


def test_at_a_table_the_host_puts_a_story_aside_and_brings_it_back(services: Services) -> None:
    bench = make_bench(services, allow=[GROUP], worlds=table_library())
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara")):
        bench.tg.add_user(user, name)
    bench.tg.add_group(GROUP, "The Table")
    begin(bench, BOB)
    for user in (ALICE, BOB):
        buttons = [b for b in scene(bench).buttons() if b["text"][:1].isdigit()]
        press(bench, user, buttons[0]["text"])
    assert bench.state(GROUP).turn == 1
    bench.say(GROUP, ALICE, "/new")
    assert bench.state_or_none(GROUP) is None
    bench.say(GROUP, BOB, "/saves")
    shelf = bench.last(GROUP)
    assert shelf.text.startswith("📚 This table's stories") and "1. The Drowned Light" in shelf.text
    press(bench, BOB, "1. The Drowned Light")
    card = bench.last(GROUP)
    assert [b["text"] for b in card.buttons()] == [
        "▶️ Come back to it", "🗑 Delete it", "📚 Back to the shelf",
    ]  # fmt: skip
    assert press(bench, BOB, "Come back to it") or "Only the host" in bench.last(GROUP).text
    assert bench.state_or_none(GROUP) is None  # a guest cannot bring it back, or delete it
    press(bench, BOB, "Delete it")
    assert bench.state_or_none(GROUP) is None and len(_campaigns(bench, GROUP)) == 1
    press(bench, ALICE, "Come back to it")
    assert bench.state(GROUP).turn == 1
    # The round is played as before.
    for user in (ALICE, BOB):
        buttons = [b for b in scene(bench).buttons() if b["text"][:1].isdigit()]
        press(bench, user, buttons[0]["text"])
    assert bench.state(GROUP).turn == 2
