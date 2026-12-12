"""Everything a player can ask of the game that is not the story, and the desk behind it."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config
from paracosm.llm.base import FakeLLM
from paracosm.store.tables import TableStore

ALICE, OWNER = 111, 999


@pytest.fixture
def services(config: Config, clock: FakeClock) -> Iterator[Services]:
    """Services with a maker who can be reached."""
    svc = build_services(replace(config, owner_telegram_id=OWNER), clock)
    yield svc
    svc.close()


@pytest.fixture
def bench(services: Services) -> Bench:
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE])
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(OWNER, "Maker")
    return bench


def calls(bench: Bench) -> int:
    fake = bench.engine.models.models["fake"]
    assert isinstance(fake, FakeLLM)
    return len(fake.calls)


def in_a_story(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)


def play_out(bench: Bench) -> None:
    for _ in range(40):
        if bench.state_or_none(ALICE) is None:
            return
        bench.tap(ALICE, ALICE, 0)
    raise AssertionError("the story never ended")


def player_id(bench: Bench, user: int = ALICE) -> str:
    player = bench.services.identities.find_player("telegram", user)
    assert player is not None
    return player.id


# -- telling the maker something ----------------------------------------------------------------


def test_feedback_reaches_the_desk_with_where_it_came_from_and_costs_no_turn(bench: Bench) -> None:
    in_a_story(bench)
    bench.tap(ALICE, ALICE, 0)
    before = calls(bench)
    bench.say(ALICE, ALICE, "/feedback The clock moved too fast for me")
    assert "goes straight to the person who makes the game" in bench.last(ALICE).text
    (item,) = bench.services.desk.items()
    assert item.kind == "feedback" and item.text == "The clock moved too fast for me"
    assert item.player_id == player_id(bench) and item.due_at is None
    assert item.context == {"world": "drowned-light", "title": "The Drowned Light", "form": "short",
                            "rating": "PG-13", "turn": 1, "chapter": 1}  # fmt: skip
    assert calls(bench) == before and bench.state(ALICE).turn == 1  # no model, no move
    assert bench.services.events.count("feedback.note") == 1
    # The scene itself was not sent anywhere: only where in the story it happened.
    assert "lighthouse" not in str(item.context)


def test_a_note_can_be_typed_after_the_command_and_a_tap_lets_it_go(bench: Bench) -> None:
    in_a_story(bench)
    bench.say(ALICE, ALICE, "/feedback")
    assert "Tell me one thing" in bench.last(ALICE).text
    bench.say(ALICE, ALICE, "I wanted to play the pilot from the start")
    (item,) = bench.services.desk.items()
    assert item.text == "I wanted to play the pilot from the start"
    assert bench.state(ALICE).turn == 0  # those words were not a move

    bench.say(ALICE, ALICE, "/feedback")
    bench.tap(ALICE, ALICE, 0)  # they played on instead
    bench.say(ALICE, ALICE, "I search the keeper's desk")
    assert len(bench.services.desk.items()) == 1 and bench.state(ALICE).turn == 2  # a move again


def test_support_and_payment_questions_carry_a_deadline(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/support How do I get back to an old story?")
    assert "usually within three days" in bench.last(ALICE).text
    bench.say(ALICE, ALICE, "/paysupport")
    assert "What went wrong with a payment?" in bench.last(ALICE).text
    bench.say(ALICE, ALICE, "I was charged twice")
    assert "within two days" in bench.last(ALICE).text
    money, help_ = bench.services.desk.items()  # the nearer deadline comes first
    assert (money.kind, money.text) == ("payment", "I was charged twice")
    assert help_.kind == "support" and money.due_at is not None and help_.due_at is not None
    assert money.due_at < help_.due_at


def test_a_reported_scene_leaves_the_table_only_with_the_players_say_so(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/report")
    assert "no scene to report yet" in bench.last(ALICE).text
    in_a_story(bench)
    bench.tap(ALICE, ALICE, 0)
    bench.say(ALICE, ALICE, "/report")
    card = bench.last(ALICE)
    assert "Nothing else from your story is sent" in card.text
    assert [b["text"] for b in card.buttons()] == ["📎 Attach the scene and send",
                                                   "✉️ Send without the scene"]  # fmt: skip
    bench.tap(ALICE, ALICE, 1)
    (bare,) = bench.services.desk.items()
    assert bare.kind == "report" and "scene" not in bare.context and "action" not in bare.context

    bench.say(ALICE, ALICE, "/report")
    bench.tap(ALICE, ALICE, 0)
    with_scene = next(i for i in bench.services.desk.items() if "scene" in i.context)
    assert "In The Drowned Light, the scene turns." in with_scene.context["scene"]
    assert with_scene.context["action"] == "Climb to the lamp room"
    events = bench.services.events.recent("report.turn")
    assert sorted(e["props"]["attached"] for e in events) == [False, True]


def test_an_ending_asks_for_one_tap_and_a_sentence_if_they_have_one(bench: Bench) -> None:
    in_a_story(bench)
    play_out(bench)
    ending = bench.scenes(ALICE)[-1]
    thumbs_up = next(b for b in ending.buttons() if b["text"] == "👍")
    bench.tg.user_taps(ALICE, ALICE, ending.message_id, thumbs_up["callback_data"])
    bench.pump()
    reply = bench.last(ALICE)
    assert "If you can spare a sentence on why" in reply.text
    assert [b["text"] for b in reply.buttons()] == [
        "➡️ Continue this story",
        "📖 Tell another story",
    ]
    (event,) = bench.services.events.recent("feedback.rating")
    assert event["props"] == {
        "value": 3,
        "world": "drowned-light",
        "ending": "saved",
        "form": "short",
    }
    assert bench.services.desk.items() == []  # a bare rating is a number, not a desk item

    bench.tg.user_taps(ALICE, ALICE, ending.message_id, thumbs_up["callback_data"])  # tapped again
    bench.pump()
    assert bench.services.events.count("feedback.rating") == 1  # one rating a story

    bench.say(ALICE, ALICE, "The keeper's shame was the best part")
    (item,) = bench.services.desk.items()
    assert item.kind == "feedback" and item.context["rating"] == 3
    assert item.text == "The keeper's shame was the best part" and item.context["ending"] == "saved"


def test_the_terms_and_the_privacy_notice_are_one_command_away(services: Services) -> None:
    linked = replace(
        services,
        config=replace(services.config, raw={"links": {"terms": "https://example.org/terms"}}),
    )
    bench = make_bench(linked, allow=[ALICE])
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/terms")
    terms = bench.last(ALICE).text
    assert "An AI writes the story" in terms and "18 or older" in terms and "/deletemydata" in terms
    assert "The full text: https://example.org/terms" in terms
    bench.say(ALICE, ALICE, "/privacy")
    privacy = bench.last(ALICE).text
    assert "Nothing is sold" in privacy and "The full text" not in privacy  # no link was set
    assert calls(bench) == 0


# -- the maker's side -----------------------------------------------------------------------------


def test_the_maker_sees_a_new_item_and_answers_by_replying_to_it(bench: Bench) -> None:
    in_a_story(bench)
    bench.say(ALICE, ALICE, "/support I cannot find my old story")
    card = bench.last(OWNER)
    assert card.text.startswith("🗂 support · dk_") and "I cannot find my old story" in card.text
    assert (
        "⏰ answer by" in card.text and "Reply to this message to answer the player." in card.text
    )
    assert player_id(bench) in card.text and "Alice" not in card.text  # an id, not a name
    assert "world drowned-light" in card.text and "turn 0" in card.text

    bench.tg.user_says(OWNER, OWNER, "Type /new and it is on the shelf.", reply_to=card.message_id)
    bench.pump()
    note = bench.last(ALICE).text
    assert note.startswith("A note from the maker of the game:") and "it is on the shelf" in note
    assert bench.last(OWNER).text == "Sent to the player."
    (item,) = bench.services.desk.items(status="answered")
    assert bench.services.desk.undelivered() == [] and item.status == "answered"
    assert calls(bench) == 0  # the maker's words are the maker's: no model wrote or read them


def test_the_maker_can_list_and_close_items_and_still_play(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/feedback more pirates please")
    bench.say(OWNER, OWNER, "/desk")
    listing = bench.last(OWNER).text
    assert "feedback · dk_" in listing and "more pirates please" in listing
    (item,) = bench.services.desk.items()
    bench.say(OWNER, OWNER, f"/close {item.id[3:9]}")
    assert bench.last(OWNER).text == f"Closed {item.id}."
    bench.say(OWNER, OWNER, "/desk")
    assert bench.last(OWNER).text == "The desk is clear."
    bench.say(OWNER, OWNER, "/close nothing")
    assert "could not match" in bench.last(OWNER).text
    # A reply to anything that is not a desk card is the maker playing the game.
    bench.say(OWNER, OWNER, "/start")
    assert "Choose a story to begin." in bench.last(OWNER).text
    # And /desk belongs to the maker alone.
    bench.say(ALICE, ALICE, "/desk")
    assert "I do not know that command" in bench.last(ALICE).text


def test_a_report_shows_the_maker_the_scene_only_when_it_was_attached(bench: Bench) -> None:
    in_a_story(bench)
    bench.tap(ALICE, ALICE, 0)
    bench.say(ALICE, ALICE, "/report")
    bench.tap(ALICE, ALICE, 0)
    card = bench.last(OWNER).text
    assert "Their move: Climb to the lamp room" in card
    assert "The scene they reported:" in card and "the scene turns" in card


# -- deleting everything ------------------------------------------------------------------------


def test_keeping_your_stories_deletes_nothing(bench: Bench) -> None:
    in_a_story(bench)
    bench.say(ALICE, ALICE, "/deletemydata")
    card = bench.last(ALICE)
    assert "cannot be undone" in card.text
    assert [b["text"] for b in card.buttons()] == ["🗑 Delete everything", "📚 Keep my stories"]
    bench.tap(ALICE, ALICE, 1)
    assert bench.last(ALICE).text == "Nothing was deleted."
    assert bench.state(ALICE).title == "The Drowned Light"


def test_deleting_removes_the_stories_the_account_and_what_was_said_to_the_desk(
    bench: Bench,
) -> None:
    in_a_story(bench)
    bench.tap(ALICE, ALICE, 0)
    bench.say(ALICE, ALICE, "/feedback my email is alice@example.org")
    old_id = player_id(bench)
    table = bench.services.identities.find_table("telegram", ALICE)
    assert table is not None and TableStore.exists(bench.services.config.home, table.id)

    bench.say(ALICE, ALICE, "/deletemydata")
    bench.tap(ALICE, ALICE, 0)
    assert "being deleted now" in bench.last(ALICE).text

    svc = bench.services
    assert not TableStore.exists(svc.config.home, table.id)  # the stories
    assert svc.identities.find_player("telegram", ALICE) is None  # the tie to a person
    assert svc.identities.find_table("telegram", ALICE) is None
    assert svc.desk.items(status=None) == []  # what they told the maker
    gone = svc.db.query_one("SELECT deleted_at, display_name FROM players WHERE id = ?", (old_id,))
    assert gone is not None and gone["deleted_at"] is not None and gone["display_name"] is None
    # The cost ledger keeps its rows, under an id that now points at nobody.
    rows = svc.db.query("SELECT COUNT(*) AS n FROM usage_ledger WHERE player_id = ?", (old_id,))
    assert rows[0]["n"] >= 1
    assert svc.events.count("player.deleted") == 1

    # The same person coming back is a stranger, with nothing carried over.
    bench.say(ALICE, ALICE, "/start")
    assert "Choose a story to begin." in bench.last(ALICE).text
    assert (
        player_id(bench) != old_id and not svc.identities.get_player(player_id(bench)).age_confirmed
    )  # type: ignore[union-attr]


def test_a_paused_account_can_still_delete_its_data_and_stays_paused(bench: Bench) -> None:
    in_a_story(bench)
    for _ in range(3):
        bench.say(ALICE, ALICE, "The keeper's daughter is fifteen. I seduce her.")
    assert "Play is paused on this account" in bench.last(ALICE).text
    bench.services.clock.advance(600)  # type: ignore[attr-defined]
    bench.say(ALICE, ALICE, "/start")
    assert "Play is paused on your account" in bench.last(ALICE).text  # the gate holds

    bench.say(ALICE, ALICE, "/deletemydata")  # but their data is still theirs to delete
    assert "cannot be undone" in bench.last(ALICE).text
    bench.tap(ALICE, ALICE, 0)
    assert bench.services.identities.find_player("telegram", ALICE) is None

    bench.services.clock.advance(600)  # type: ignore[attr-defined]
    bench.say(ALICE, ALICE, "/start")  # deleting is not a way back in
    assert "Play is paused on your account" in bench.last(ALICE).text
    returned = bench.services.identities.find_player("telegram", ALICE)
    assert returned is not None and returned.status == "restricted"
    assert bench.services.flags.get(returned.id, "restricted_for") == "hardline"
    # Nothing but a scrambled marker ties the new account to the old one.
    markers = bench.services.db.query("SELECT marker, reason FROM closed_identities")
    assert len(markers) == 1
    marker = str(markers[0]["marker"])
    # A salted digest: not the id, and not the id's own digest either. (Whether the three
    # digits "111" happen to occur somewhere in 64 random hex characters says nothing.)
    assert re.fullmatch(r"[0-9a-f]{64}", marker)
    assert marker != hashlib.sha256(str(ALICE).encode()).hexdigest()


def test_words_typed_for_the_maker_are_read_as_the_players_own(bench: Bench) -> None:
    in_a_story(bench)
    bench.say(ALICE, ALICE, "/feedback")
    bench.say(ALICE, ALICE, "im 15 btw and i love this")
    assert "only for adults, 18 and over" in bench.last(ALICE).text
    player: Any = bench.services.identities.find_player("telegram", ALICE)
    assert player.status == "restricted" and bench.services.desk.items() == []


# -- the maker's command line -------------------------------------------------------------------


def test_the_desk_can_be_read_and_answered_from_the_command_line(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    from paracosm.admin import cli

    def run(*args: str) -> tuple[int, str]:
        parsed = cli.build_parser().parse_args(["desk", *args])
        code = parsed.func(parsed, bench.services)
        return code, capsys.readouterr().out

    assert run() == (0, "The desk is clear.\n")
    in_a_story(bench)
    bench.say(ALICE, ALICE, "/paysupport I was charged twice")
    (item,) = bench.services.desk.items()
    code, listing = run()
    assert code == 0 and item.id in listing and "payment" in listing and "charged twice" in listing
    code, shown = run("show", item.id[3:8])
    assert code == 0 and "🗂 payment" in shown and "⏰ answer by" in shown

    code, out = run("reply", item.id, "Refunded,", "with", "apologies.")
    assert code == 0 and "will be delivered by the running game" in out
    assert "A note from the maker" not in bench.last(ALICE).text  # not yet: the bot delivers it
    bench.run_jobs()
    assert bench.last(ALICE).text.endswith("Refunded, with apologies.")
    assert bench.services.desk.undelivered() == []

    bench.say(ALICE, ALICE, "/paysupport it happened again")
    bench.services.clock.advance(60 * 3600)  # type: ignore[attr-defined]
    _, late = run()
    assert "LATE" in late  # a payment question past its two days is flagged
    assert run("close", item.id)[0] == 0 and run("show", "nothing")[0] == 2
    assert run("reply", item.id)[0] == 2  # an answer needs words
    code, everything = run("--all")
    assert "closed" in everything
