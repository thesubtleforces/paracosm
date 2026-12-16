"""The commons: who makes this, the board and its votes, what shipped, and where a player stands."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import Bench, make_bench
from paracosm.admin.cli import main
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.community.board import BoardError
from paracosm.community.loop import close_pick, send_note, ship, to_board
from paracosm.config import Config, load_config

ALICE, BOB, CARA, MAKER, GROUP = 111, 222, 333, 999, -100_555
DAY = 86_400.0


def config_at(tmp_path: Path, home: Path, maker: str = "") -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = {MAKER}\n{maker}')
    return load_config(path, home=home)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    services = build_services(config_at(tmp_path, home), clock)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, confirmed=[ALICE, BOB, CARA, MAKER], plans=True)
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara"), (MAKER, "The Maker")):
        bench.tg.add_user(user, name)
        bench.say(user, user, "/start")  # everyone has met the game
    return bench


def pid(bench: Bench, user: int) -> str:
    return bench.services.identities.player_for("telegram", user).id


def finished(bench: Bench, *users: int, stories: int = 1) -> None:
    """These players have played a story through."""
    with bench.services.db.tx() as conn:
        for user in users:
            conn.execute("UPDATE players SET stories_finished = ? WHERE id = ?",
                         (stories, pid(bench, user)))  # fmt: skip


def said(bench: Bench, user: int) -> str:
    return bench.tg.texts(user)[-1]


def heard(bench: Bench, user: int, words: str) -> int:
    return sum(1 for text in bench.tg.texts(user) if words in text)


# -- who makes this ------------------------------------------------------------------------------


def test_about_says_an_ai_writes_it_and_how_to_reach_the_maker(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/about")
    about = said(bench, ALICE)
    assert "Game Master that is an AI" in about and "The dice are real" in about
    assert "has not signed this page yet" in about
    assert "/feedback reaches me" in about and "/board" in about


def test_about_is_signed_once_the_maker_gives_a_name(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    maker = ('[maker]\nname = "Robin"\nabout = "I built the game I wanted to play."\n'
             'devlog = "https://t.me/example_devlog"\n')  # fmt: skip
    svc = build_services(config_at(tmp_path, home, maker), clock)
    try:
        bench = make_bench(svc, confirmed=[ALICE])
        bench.tg.add_user(ALICE, "Alice")
        bench.say(ALICE, ALICE, "/about")
        about = said(bench, ALICE)
        assert "It is made by one person: Robin." in about
        assert "I built the game I wanted to play." in about
        assert "The dev log: https://t.me/example_devlog" in about
    finally:
        svc.close()


# -- the board -----------------------------------------------------------------------------------


def test_the_board_shows_every_column_and_never_a_date(bench: Bench) -> None:
    board = bench.services.board
    bench.say(ALICE, ALICE, "/board")
    assert "Nothing is on it yet" in said(bench, ALICE)

    board.add("Pictures in every scene", status="now")
    board.add("Play by voice", status="next")
    wanted = board.add("A map of where I have been")
    declined = board.add("Stories with no limits at all")
    board.move(declined.id, "declined", "The game keeps its lines, at every rating.")
    done = board.add("Faster first scene")
    ship(bench.services, done.id)
    finished(bench, BOB)
    assert board.vote(wanted.id, pid(bench, BOB)) == "voted"

    bench.say(ALICE, ALICE, "/board")
    card = bench.last(ALICE)
    for words in ("🔨 Now", "Pictures in every scene", "⏭ Next", "Play by voice",
                  "A map of where I have been · 1 for it", "✅ Shipped lately",
                  "Faster first scene", "🚫 Not going to happen, and why",
                  "Stories with no limits at all: The game keeps its lines"):  # fmt: skip
        assert words in card.text, words
    assert card.text.index("Now") < card.text.index("Next") < card.text.index("Asked for")
    assert not re.search(r"20\d\d|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b",
                         card.text), "a date is a promise"  # fmt: skip
    labels = [b["text"] for b in card.buttons()]
    # What is still open to her, the most wanted first.
    assert labels == ["👍 A map of where I have been", "👍 Play by voice"]


def test_a_vote_is_for_someone_who_has_finished_a_story_and_counts_once(bench: Bench) -> None:
    board = bench.services.board
    item = board.add("A map of where I have been")
    bench.say(ALICE, ALICE, "/board")
    bench.tap_label(ALICE, ALICE, "A map")
    assert "Votes are for players who have finished a story" in said(bench, ALICE)
    assert board.get(item.id).votes == 0  # type: ignore[union-attr]

    finished(bench, ALICE)
    bench.tap_label(ALICE, ALICE, "A map")
    assert "Counted: A map of where I have been" in said(bench, ALICE)
    bench.tap_label(ALICE, ALICE, "A map")  # the old button, tapped again
    assert "already for that one" in said(bench, ALICE)
    assert board.get(item.id).votes == 1  # type: ignore[union-attr]

    bench.say(ALICE, ALICE, "/board")
    card = bench.last(ALICE)
    assert "you are for it" in card.text and not card.buttons()
    assert bench.services.events.count("board.voted") == 1


def test_an_item_that_is_no_longer_open_takes_no_votes(bench: Bench) -> None:
    board = bench.services.board
    item = board.add("A map of where I have been")
    finished(bench, ALICE)
    bench.say(ALICE, ALICE, "/board")
    board.move(item.id, "declined", "Not this year: it needs the app.")
    bench.tap_label(ALICE, ALICE, "A map")
    assert "no longer open to votes" in said(bench, ALICE)
    board.remove(item.id)
    bench.tap_label(ALICE, ALICE, "A map")
    assert "no longer on the board" in said(bench, ALICE)


def test_the_boards_own_rules(svc: Services) -> None:
    board = svc.board
    item = board.add("  A   title  with   spaces ")
    assert item.title == "A title with spaces" and item.status == "considering"
    with pytest.raises(BoardError, match="needs the reason"):
        board.move(item.id, "declined")
    with pytest.raises(BoardError, match="use ship"):
        board.move(item.id, "shipped")
    with pytest.raises(BoardError, match="needs a title"):
        board.add("   ")
    with pytest.raises(BoardError):
        board.add("Done already", status="shipped")
    shipped, _ = board.ship(item.id)
    assert shipped.status == "shipped" and shipped.shipped_at is not None
    with pytest.raises(BoardError, match="stays shipped"):
        board.move(item.id, "now")
    assert board.find(item.id[:9]) is not None and board.find("a title with spaces") is not None
    assert board.find("") is None and board.find("no such thing") is None


# -- closing the loop ----------------------------------------------------------------------------


def test_a_note_becomes_an_item_in_one_tap_and_its_player_hears(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/feedback I wish I could see a map of where I have been")
    card = next(m for m in reversed(bench.tg.bot_messages(MAKER)) if "🗂 feedback" in m.text)
    assert [b["text"] for b in card.buttons()] == ["➕ Put on the board"]

    bench.tap_label(MAKER, MAKER, "Put on the board")
    (item,) = svc.board.items()
    assert item.title == "I wish I could see a map of where I have been"
    assert item.status == "considering" and item.votes == 1  # the asker is its first voice
    assert f"On the board: {item.title}" in said(bench, MAKER)
    bench.pump()
    assert heard(bench, ALICE, "Something you told me is on the board now") == 1
    assert svc.board.voices(item.id) == [(pid(bench, ALICE), "asked")]


def test_a_shipped_item_tells_exactly_those_who_asked_or_voted_and_only_once(
    bench: Bench,
) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/feedback a map of where I have been")
    note = svc.desk.items()[0]
    item = to_board(svc, note.id, "A map of where you have been")
    finished(bench, BOB, CARA)
    assert svc.board.vote(item.id, pid(bench, BOB)) == "voted"
    bench.pump()

    bench.say(MAKER, MAKER, f"/ship {item.id} It is under /map.")
    assert "Shipped: A map of where you have been. 2 told" in said(bench, MAKER)
    bench.pump()
    asked = "You asked for this, and it is live: A map of where you have been. It is under /map."
    assert heard(bench, ALICE, asked) == 1
    assert heard(bench, BOB, "You voted for this, and it is live") == 1
    assert heard(bench, CARA, "it is live") == 0  # she neither asked nor voted
    assert heard(bench, MAKER, "it is live") == 0

    # Said again, by mistake or after a crash: nobody hears twice.
    bench.say(MAKER, MAKER, f"/ship {item.id}")
    assert "had already shipped. Nobody is told twice" in said(bench, MAKER)
    assert ship(svc, item.id).told == 0
    bench.pump()
    bench.run_jobs()
    assert heard(bench, ALICE, "it is live") == 1 and heard(bench, BOB, "it is live") == 1
    assert [n.title for n in svc.news.latest()] == ["A map of where you have been"]
    assert svc.events.count("board.shipped") == 1


def test_those_who_say_so_are_named_beside_what_they_asked_for(bench: Bench) -> None:
    svc = bench.services
    item = svc.board.add("A map of where you have been", asked_by=pid(bench, ALICE))
    finished(bench, BOB)
    svc.board.vote(item.id, pid(bench, BOB))
    ship(svc, item.id, "It is under /map.")
    bench.pump()
    notice = bench.tg.bot_messages(BOB)[-1]
    assert [b["text"] for b in notice.buttons()] == ["🖊 Name me in the notes"]

    bench.tap_label(BOB, BOB, "Name me")
    assert "Your name will be beside it" in said(bench, BOB)
    bench.say(CARA, CARA, "/news")
    news = said(bench, CARA)
    assert "✅ A map of where you have been · today" in news and "It is under /map." in news
    assert "Asked for by Bob." in news and "Alice" not in news  # she did not say she may be


def test_the_news_is_the_log_of_what_changed(bench: Bench, clock: FakeClock) -> None:
    bench.say(ALICE, ALICE, "/news")
    assert "Nothing has been written here yet" in said(bench, ALICE)
    bench.services.news.post("The first week", "Forty stories reached an ending.")
    clock.advance(3 * DAY)
    bench.services.news.post("Tables of six")
    bench.say(ALICE, ALICE, "/news")
    news = said(bench, ALICE)
    assert news.index("Tables of six · today") < news.index("The first week · 3 days ago")
    assert "Forty stories reached an ending." in news


# -- notes from the maker ------------------------------------------------------------------------


def test_a_note_from_the_maker_goes_only_to_those_who_asked_for_notes(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/notes")
    card = bench.last(ALICE)
    assert "Never an advert" in card.text and "Notes from the maker: off." in card.text
    bench.tap_label(ALICE, ALICE, "Send me the notes")
    assert "You will get the notes" in said(bench, ALICE)
    bench.say(BOB, BOB, "/notes")
    bench.tap_label(BOB, BOB, "Send me the notes")
    svc.identities.set_status(pid(bench, BOB), "restricted")  # a paused account hears nothing

    bench.say(MAKER, MAKER, "/note Tables of six are in. Tell me how they play.")
    assert "Sent to 1 who asked for notes" in said(bench, MAKER)
    bench.pump()
    note = said(bench, ALICE)
    assert "A note from the maker of this game" in note
    assert (
        "Tables of six are in. Tell me how they play." in note and "/notes turns these off" in note
    )
    assert heard(bench, BOB, "A note from") == 0 and heard(bench, CARA, "A note from") == 0

    # They were promised no more than one a week, and the game holds the maker to it.
    bench.say(MAKER, MAKER, "/note And another thing.")
    assert "promised no more than one a week" in said(bench, MAKER)
    bench.pump()
    assert heard(bench, ALICE, "And another thing") == 0

    bench.say(ALICE, ALICE, "/notes")
    bench.tap_label(ALICE, ALICE, "Stop the notes")
    _, told = send_note(svc, "A second note.", force=True)
    assert told == 0
    with pytest.raises(ValueError):
        send_note(svc, "   ")


def test_a_week_away_is_said_plainly_to_whoever_writes(bench: Bench, clock: FakeClock) -> None:
    bench.say(MAKER, MAKER, "/away 5")
    assert "Away until" in said(bench, MAKER) and "Payment questions keep" in said(bench, MAKER)
    bench.say(ALICE, ALICE, "/feedback the map is lovely")
    reply = said(bench, ALICE)
    assert "Thank you." in reply and "The maker is away until" in reply and "is kept" in reply
    bench.say(ALICE, ALICE, "/paysupport I was charged twice")
    assert "away" not in said(bench, ALICE)  # money keeps its own deadline
    assert len(bench.services.desk.items()) == 2  # and nothing is dropped meanwhile

    clock.advance(6 * DAY)
    bench.say(BOB, BOB, "/feedback hello")
    assert "away" not in said(bench, BOB)  # it ends by itself
    bench.say(MAKER, MAKER, "/away 3")
    bench.say(MAKER, MAKER, "/back")
    assert "You are back" in said(bench, MAKER)
    bench.say(CARA, CARA, "/feedback hello again")
    assert "away" not in said(bench, CARA)


# -- where a player stands -----------------------------------------------------------------------


def test_me_shows_the_plan_the_stories_and_the_marks(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/me")
    card = bench.last(ALICE)
    assert "You, here" in card.text and "Stories finished: 0." in card.text
    assert "Visitor" in card.text and "📖" not in card.text
    assert [b["text"] for b in card.buttons()] == [
        "✉️ Send me the notes", "🔔 Remind me when a story waits",
    ]  # fmt: skip
    assert "Reminders are off: I never write first." in card.text

    finished(bench, ALICE, stories=5)
    item = svc.board.add("A map", asked_by=pid(bench, ALICE))
    svc.sales.enrol_founder(pid(bench, ALICE), "pilot")
    bench.say(ALICE, ALICE, "/me")
    card = bench.last(ALICE)
    assert "🏛 Founder No. 1" in card.text and "📚 Five endings" in card.text
    assert "🗳 Has a say on the board" in card.text
    assert "You are on the Founders' wall by number only." in card.text
    assert "🏛 Put my name on the wall" in [b["text"] for b in card.buttons()]

    ship(svc, item.id)
    bench.say(ALICE, ALICE, "/me")
    page = [text for text in bench.tg.texts(ALICE) if "You, here" in text][-1]
    assert "💡 Asked for something that shipped" in page


def test_the_founders_wall_names_only_those_who_asked_to_be_named(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    maker = '[maker]\nfounders_room = "https://t.me/+example"\n'
    svc = build_services(config_at(tmp_path, home, maker), clock)
    try:
        bench = make_bench(svc, confirmed=[ALICE, BOB, CARA])
        for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara")):
            bench.tg.add_user(user, name)
            bench.say(user, user, "/start")
        bench.say(CARA, CARA, "/founders")
        assert "There are no Founders yet" in said(bench, CARA)
        svc.sales.enrol_founder(pid(bench, ALICE), "pilot")
        svc.sales.enrol_founder(pid(bench, BOB), "pilot")
        bench.say(ALICE, ALICE, "/me")
        assert "The Founders' room, where I am: https://t.me/+example" in bench.last(ALICE).text
        bench.tap_label(ALICE, ALICE, "Put my name on the wall")

        bench.say(CARA, CARA, "/founders")
        wall = said(bench, CARA)
        assert "2 of 100 numbers are taken" in wall
        assert "No. 1 · Alice" in wall and "No. 2 · a Founder" in wall and "Bob" not in wall
        assert "example" not in wall  # the room is the Founders' own
        bench.say(CARA, CARA, "/me")
        assert "example" not in bench.last(CARA).text
        bench.say(ALICE, ALICE, "/me")
        bench.tap_label(ALICE, ALICE, "Take my name off the wall")
        bench.say(CARA, CARA, "/founders")
        assert "Alice" not in said(bench, CARA)
    finally:
        svc.close()


def test_what_is_a_players_own_is_answered_in_their_own_chat(bench: Bench) -> None:
    bench.tg.add_group(GROUP, "A table")
    bench.services.news.post("Tables of six")
    for command in ("/me", "/board", "/notes", "/founders"):
        bench.say(GROUP, ALICE, command)
        assert "for our own chat" in bench.tg.texts(GROUP)[-1], command
    bench.say(GROUP, ALICE, "/about")
    assert "Game Master that is an AI" in bench.tg.texts(GROUP)[-1]
    bench.say(GROUP, ALICE, "/news")
    assert "Tables of six" in bench.tg.texts(GROUP)[-1]


def test_deleting_an_account_takes_its_votes_and_leaves_the_item(bench: Bench) -> None:
    svc = bench.services
    item = svc.board.add("A map", asked_by=pid(bench, ALICE))
    finished(bench, BOB)
    svc.board.vote(item.id, pid(bench, BOB))
    bench.say(BOB, BOB, "/deletemydata")
    bench.tap(BOB, BOB, 0)
    kept = svc.board.get(item.id)
    assert kept is not None and kept.votes == 1  # the item is the maker's; Alice still asked


# -- built, and switched off ---------------------------------------------------------------------


def test_the_founders_pick_is_off_until_switched_on_and_then_one_pick_a_month(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    first, second = svc.board.add("Play by voice"), svc.board.add("A map")
    svc.board.set_pick(first.id, True)
    svc.board.set_pick(second.id, True)
    svc.sales.enrol_founder(pid(bench, ALICE), "pilot")
    svc.sales.enrol_founder(pid(bench, BOB), "pilot")
    bench.say(ALICE, ALICE, "/pick")
    assert "not open at the moment" in said(bench, ALICE)

    svc.switches.set("founders_pick", True)
    bench.say(CARA, CARA, "/pick")
    assert "is for Founders" in said(bench, CARA)
    bench.say(ALICE, ALICE, "/pick")
    assert "Choose the one you want next" in bench.last(ALICE).text
    bench.tap_label(ALICE, ALICE, "Play by voice")
    assert "Your pick this month: Play by voice." in said(bench, ALICE)
    bench.tap_label(ALICE, ALICE, "A map")
    assert "Your pick is moved to: A map." in said(bench, ALICE)
    bench.say(BOB, BOB, "/pick")
    bench.tap_label(BOB, BOB, "A map")

    winner = close_pick(svc)
    assert winner is not None and winner.title == "A map" and winner.status == "next"
    assert svc.news.latest()[0].title == "The Founders picked: A map"
    assert "2 Founders chose it" in svc.news.latest()[0].body
    clock.advance(32 * DAY)
    assert close_pick(svc) is None  # a new month begins with nobody's pick


def test_the_world_jam_is_off_until_switched_on(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/jam The Salt Road: a caravan that trades in memories")
    assert "not open at the moment" in said(bench, ALICE)

    svc.switches.set("world_jam", True)
    bench.say(ALICE, ALICE, "/jam The Salt Road: a caravan that trades in memories")
    assert "for players who have finished a story" in said(bench, ALICE)
    finished(bench, ALICE, BOB)
    bench.say(ALICE, ALICE, "/jam The Salt Road: a caravan that trades in memories")
    assert "Your world is in: The Salt Road." in said(bench, ALICE)
    bench.say(ALICE, ALICE, "/jam Another: one more")
    assert "already put a world forward this month" in said(bench, ALICE)
    bench.say(BOB, BOB, "/jam just a title")
    assert "To enter yours" in said(bench, BOB)

    bench.say(ALICE, ALICE, "/jam")
    assert not bench.last(ALICE).buttons()  # nobody votes for their own
    bench.say(BOB, BOB, "/jam")
    assert "The Salt Road: a caravan that trades in memories" in bench.last(BOB).text
    bench.tap_label(BOB, BOB, "The Salt Road")
    assert "Counted." in said(bench, BOB)
    bench.tap_label(BOB, BOB, "The Salt Road")
    assert "already voted for that one" in said(bench, BOB)
    assert svc.events.count("jam.entered") == 1 and svc.events.count("jam.voted") == 1


# -- the maker's command line --------------------------------------------------------------------


def test_the_board_and_the_news_from_the_command_line(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    svc = bench.services
    base = ["--config", str(svc.config.home.parent / "paracosm.toml"), "--home",
            str(svc.config.home)]  # fmt: skip
    assert main([*base, "board"]) == 0
    assert "The board is empty" in capsys.readouterr().out
    assert main([*base, "board", "add", "A", "map", "of", "where", "you", "have", "been"]) == 0
    item_id = capsys.readouterr().out.split()[0]
    assert main([*base, "board", "add", "Stories with no limits", "--to", "considering"]) == 0
    other = capsys.readouterr().out.split()[0]
    assert main([*base, "board", "decline", other]) == 1  # no reason, no decline
    assert "needs the reason" in capsys.readouterr().err
    assert main([*base, "board", "decline", other, "--reason", "The game keeps its lines."]) == 0
    finished(bench, ALICE)
    svc.board.vote(item_id, pid(bench, ALICE))
    assert main([*base, "board", "ship", item_id, "--note", "It is under /map."]) == 0
    assert "1 will be told by the running game" in capsys.readouterr().out
    assert main([*base, "board", "ship", item_id]) == 0
    assert "Nobody is told twice" in capsys.readouterr().out
    bench.run_jobs()
    assert heard(bench, ALICE, "You voted for this, and it is live") == 1

    assert main([*base, "board"]) == 0
    out = capsys.readouterr().out
    assert "SHIPPED" in out and "DECLINED" in out and "(The game keeps its lines.)" in out
    assert main([*base, "board", "remove", other]) == 2  # asks for --yes
    assert main([*base, "board", "remove", other, "--yes"]) == 0
    assert main([*base, "board", "move", "nonsense", "now"]) == 1

    assert main([*base, "news", "post", "The first week", "--body", "Forty endings."]) == 0
    assert main([*base, "news"]) == 0
    out = capsys.readouterr().out
    assert "The first week" in out and "shipped" in out
    assert main([*base, "news", "draft"]) == 0
    draft = capsys.readouterr().out
    assert draft.startswith("DRAFT: rewrite this in your own words")
    assert "Shipped this week\n- A map of where you have been (1 asked for it)" in draft


def test_nothing_goes_beyond_the_game_unasked(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    svc = bench.services
    base = ["--config", str(svc.config.home.parent / "paracosm.toml"), "--home",
            str(svc.config.home)]  # fmt: skip
    entry = svc.news.post("The first week", "Forty endings.")
    assert main([*base, "news", "publish", entry.id, "--yes"]) == 1
    assert "Nowhere to send it" in capsys.readouterr().err

    bench.say(ALICE, ALICE, "/notes")
    bench.tap_label(ALICE, ALICE, "Send me the notes")
    assert main([*base, "note", "Tables", "of", "six", "are", "in."]) == 2  # shown, not sent
    out = capsys.readouterr().out
    assert "This goes to 1 players" in out and "Add --yes" in out
    bench.run_jobs()
    assert heard(bench, ALICE, "A note from") == 0
    assert main([*base, "note", "Tables", "of", "six", "are", "in.", "--yes"]) == 0
    bench.run_jobs()
    assert heard(bench, ALICE, "Tables of six are in.") == 1


def test_publishing_shows_what_would_go_and_waits_for_yes(
    tmp_path: Path, home: Path, clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    maker = '[maker]\nchannel = "@example_devlog"\n'
    svc = build_services(config_at(tmp_path, home, maker), clock)
    try:
        entry = svc.news.post("The first week", "Forty endings.")
        base = ["--config", str(tmp_path / "paracosm.toml"), "--home", str(home)]
        assert main([*base, "news", "publish", entry.id]) == 2
        out = capsys.readouterr().out
        assert "This would go to @example_devlog, where anyone can read it" in out
        assert "Forty endings." in out and svc.news.get(entry.id).published_at is None  # type: ignore[union-attr]
    finally:
        svc.close()
