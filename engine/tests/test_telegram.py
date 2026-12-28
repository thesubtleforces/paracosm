"""The Telegram layer: the fake, the router, the inbox and poller, the paced sender."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import make_bench
from paracosm.app import build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.store.db import MainDB
from paracosm.telegram.client import (
    Bot,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    button,
    inline_keyboard,
)
from paracosm.telegram.fake import FakeTelegram
from paracosm.telegram.poller import Inbox, Poller
from paracosm.telegram.router import MAX_TEXT_IN, route
from paracosm.telegram.sender import PacedSender
from test_party import open_table, press

ALICE, BOB = 111, 222
GROUP = -5001


@pytest.fixture
def tg(clock: FakeClock) -> FakeTelegram:
    fake = FakeTelegram(clock)
    fake.add_user(ALICE, "Alice")
    fake.add_user(BOB, "Bob")
    fake.add_group(GROUP)
    return fake


def _route(tg: FakeTelegram, update: dict) -> object:
    return route(update, bot_id=tg.me["id"], bot_username=tg.me["username"])


# -- the fake behaves like Telegram where it matters --------------------------------------


def test_blank_and_broken_messages_are_refused(tg: FakeTelegram) -> None:
    bot = Bot(tg)
    for blank in ("", "   ", "\n"):
        with pytest.raises(TelegramError, match="text is empty"):
            bot.send_message(ALICE, blank)
    with pytest.raises(TelegramError, match="can't parse"):
        bot.send_message(ALICE, "5 < 6 and <script>")
    with pytest.raises(TelegramError, match="can't parse"):
        bot.send_message(ALICE, "<b>never closed")
    with pytest.raises(TelegramError, match="too long"):
        bot.send_message(ALICE, "x" * 4097)
    with pytest.raises(ValueError):
        button("Go", "x" * 65)
    sent = bot.send_message(ALICE, "<b>The door</b> is &lt;open&gt;.")
    assert sent["message_id"] == 1


def test_an_unchanged_edit_is_refused_like_telegram_does(tg: FakeTelegram) -> None:
    bot = Bot(tg)
    message_id = bot.send_message(ALICE, "…")["message_id"]
    bot.edit_message_text(ALICE, message_id, "The scene.")
    with pytest.raises(TelegramError) as again:
        bot.edit_message_text(ALICE, message_id, "The scene.")
    assert again.value.not_modified
    assert tg.texts(ALICE) == ["The scene."]
    assert "…" in tg.everything_shown(ALICE)


# -- router ----------------------------------------------------------------------------


def test_identity_comes_from_the_update_itself(tg: FakeTelegram) -> None:
    first = _route(tg, tg.user_says(ALICE, ALICE, "look around"))
    second = _route(tg, tg.user_says(GROUP, BOB, "/sheet"))
    assert (first.kind, first.chat_id, first.user_id, first.chat_type) == (
        "action", ALICE, ALICE, "private",
    )  # fmt: skip
    assert first.action_kind == "typed" and first.text == "look around"
    assert (second.chat_id, second.user_id, second.chat_type) == (GROUP, BOB, "group")
    assert second.action_kind == "command" and second.data["name"] == "sheet"


def test_table_talk_in_a_group_is_dropped_even_with_privacy_mode_off(clock: FakeClock) -> None:
    tg = FakeTelegram(clock, privacy_mode=False)  # as July's groups were set up
    tg.add_user(ALICE)
    tg.add_group(GROUP)
    chatter = _route(tg, tg.user_says(GROUP, ALICE, "did you see the game last night"))
    assert (chatter.kind, chatter.reason) == ("drop", "unaddressed")
    voice = _route(tg, tg.user_says(GROUP, ALICE, "", extra={"text": None, "voice": {}}))
    assert voice.kind == "drop"

    bot_msg = Bot(tg).send_message(GROUP, "What do you do?")["message_id"]
    reply = _route(tg, tg.user_says(GROUP, ALICE, "I pick the lock", reply_to=bot_msg))
    assert reply.kind == "action" and reply.action_kind == "typed"
    assert reply.data["reply_to_message_id"] == bot_msg


def test_commands_and_start_payloads(tg: FakeTelegram) -> None:
    other = _route(tg, tg.user_says(GROUP, ALICE, "/roll@some_other_bot"))
    assert (other.kind, other.reason) == ("drop", "command_for_another_bot")
    mine = _route(tg, tg.user_says(GROUP, ALICE, f"/help@{tg.me['username']}"))
    assert mine.action_kind == "command" and mine.data["name"] == "help"
    start = _route(tg, tg.user_says(ALICE, ALICE, "/start daily-2026-12-12"))
    assert start.action_kind == "start" and start.data["payload"] == "daily-2026-12-12"
    hostile = _route(tg, tg.user_says(ALICE, ALICE, "/start ../../etc/passwd"))
    assert hostile.action_kind == "start" and hostile.data["payload"] == ""


def test_taps_long_text_non_text_and_bots(tg: FakeTelegram) -> None:
    bot = Bot(tg)
    message_id = bot.send_message(
        ALICE, "Choose.", reply_markup=inline_keyboard([[button("Open the door", "v1:3:a:0")]])
    )["message_id"]
    tap = _route(tg, tg.user_taps(ALICE, ALICE, message_id, "v1:3:a:0"))
    assert tap.action_kind == "tap" and tap.data["data"] == "v1:3:a:0"
    assert tap.data["message_id"] == message_id and tap.data["callback_id"]

    long = _route(tg, tg.user_says(ALICE, ALICE, "a" * 5000))
    assert len(long.text) == MAX_TEXT_IN and long.data["truncated"] is True

    voice = _route(tg, tg.user_says(ALICE, ALICE, "", extra={"text": None, "voice": {}}))
    assert voice.action_kind == "typed" and voice.data["unsupported"] == "voice"

    update = tg.user_says(ALICE, ALICE, "hello")
    update["message"]["from"]["is_bot"] = True
    assert _route(tg, update).reason == "from_a_bot"


def test_a_group_upgrade_is_reported_as_a_move(tg: FakeTelegram) -> None:
    moved = _route(tg, tg.migrate_group(GROUP, -1001234567890))
    assert (moved.kind, moved.reason) == ("service", "migrate")
    assert moved.data == {"old": GROUP, "new": -1001234567890}


def test_payment_and_subscription_updates_take_the_fast_path(tg: FakeTelegram) -> None:
    pre = _route(tg, tg.push_update({"pre_checkout_query": {"id": "q1", "from": {"id": ALICE}}}))
    assert (pre.kind, pre.reason, pre.user_id) == ("fast", "pre_checkout", ALICE)
    sub = _route(tg, tg.push_update({"subscription": {"state": "canceled"}}))
    assert (sub.kind, sub.reason) == ("fast", "subscription")
    unknown = _route(tg, tg.push_update({"poll": {}}))
    assert unknown.kind == "drop"


# -- inbox and poller --------------------------------------------------------------------


def test_every_update_is_handed_over_exactly_once(
    tg: FakeTelegram, db: MainDB, clock: FakeClock
) -> None:
    seen: list[int] = []
    poller = Poller(Bot(tg), db, lambda u: seen.append(u["update_id"]), clock=clock)
    first = tg.user_says(ALICE, ALICE, "one")
    second = tg.user_says(ALICE, ALICE, "two")
    assert poller.poll_once(timeout=0) == 2
    assert seen == [first["update_id"], second["update_id"]]
    assert poller.offset() == second["update_id"] + 1
    assert poller.poll_once(timeout=0) == 0

    # Telegram delivers an old update again (the confirmation was lost): nothing repeats.
    db.kv_set("telegram:offset", "0")
    tg._updates.append(first)  # noqa: SLF001
    assert poller.poll_once(timeout=0) == 0
    assert seen == [first["update_id"], second["update_id"]]


def test_updates_received_before_a_crash_are_replayed_after_it(
    tg: FakeTelegram, db: MainDB, clock: FakeClock
) -> None:
    handled: list[int] = []
    inbox = Inbox(db, clock)

    def crashing(update: dict) -> None:
        raise RuntimeError("process died before handling")

    update = tg.user_says(ALICE, ALICE, "open the door")
    with pytest.raises(RuntimeError):
        Poller(Bot(tg), db, crashing, clock=clock).poll_once(timeout=0)
    assert tg.pending_updates() == 1  # still held by Telegram until the next poll confirms

    def handle(u: dict) -> None:
        handled.append(u["update_id"])
        inbox.done(u["update_id"])

    restarted = Poller(Bot(tg), db, handle, clock=clock)
    assert restarted.replay_pending() == 1
    assert handled == [update["update_id"]]
    assert restarted.replay_pending() == 0
    assert restarted.poll_once(timeout=0) == 0  # already in the inbox, not handled twice
    assert handled == [update["update_id"]]


def test_the_inbox_forgets_only_old_finished_updates(db: MainDB, clock: FakeClock) -> None:
    inbox = Inbox(db, clock)
    assert inbox.put(1, {"update_id": 1}) and not inbox.put(1, {"update_id": 1})
    inbox.put(2, {"update_id": 2})
    inbox.done(1)
    clock.advance(4 * 86_400)
    assert inbox.prune() == 1
    assert [u["update_id"] for u in inbox.pending()] == [2]


# -- paced sender ------------------------------------------------------------------------


def test_sends_to_one_chat_are_spaced_a_second_apart(tg: FakeTelegram, clock: FakeClock) -> None:
    sender = PacedSender(tg, clock)
    for n in range(3):
        sender.call("sendMessage", {"chat_id": ALICE, "text": f"m{n}"}, chat_id=ALICE)
    assert clock.slept == [1.0, 1.0]
    sender.call("sendMessage", {"chat_id": BOB, "text": "hi"}, chat_id=BOB)
    assert clock.slept == [1.0, 1.0]  # a different chat does not wait


def test_a_group_gets_at_most_twenty_messages_a_minute(tg: FakeTelegram, clock: FakeClock) -> None:
    sender = PacedSender(tg, clock)
    start = clock.now()
    for n in range(21):
        sender.call("sendMessage", {"chat_id": GROUP, "text": f"m{n}"}, chat_id=GROUP)
    assert clock.now() - start >= 60.0
    assert len(tg.texts(GROUP)) == 21


def test_flood_refusals_wait_and_retry(tg: FakeTelegram, clock: FakeClock) -> None:
    sender = PacedSender(tg, clock)
    tg.fail_next("sendMessage", "flood:7")
    sender.call("sendMessage", {"chat_id": ALICE, "text": "hello"}, chat_id=ALICE)
    assert 7.0 in clock.slept and tg.texts(ALICE) == ["hello"]


def test_only_repeatable_calls_are_repeated_after_a_timeout(
    tg: FakeTelegram, clock: FakeClock
) -> None:
    sender = PacedSender(tg, clock)
    # A send that timed out after being applied must not be sent again: that is a duplicate.
    tg.fail_next("sendMessage", "timeout_after")
    with pytest.raises(TelegramTimeout):
        sender.call("sendMessage", {"chat_id": ALICE, "text": "scene"}, chat_id=ALICE)
    assert tg.texts(ALICE) == ["scene"] and tg.count_calls("sendMessage") == 1

    # An edit can be repeated safely; the second attempt finds nothing to change.
    message_id = tg.last_bot_message(ALICE).message_id
    tg.fail_next("editMessageText", "timeout_after")
    with pytest.raises(TelegramError) as not_modified:
        sender.call(
            "editMessageText",
            {"chat_id": ALICE, "message_id": message_id, "text": "scene, revised"},
            chat_id=ALICE,
            repeatable=True,
        )
    assert not_modified.value.not_modified
    assert tg.texts(ALICE) == ["scene, revised"]

    # A call that never left is always retried.
    tg.fail_next("sendMessage", "unreachable", times=2)
    sender.call("sendMessage", {"chat_id": BOB, "text": "hi"}, chat_id=BOB)
    assert tg.texts(BOB) == ["hi"]
    tg.fail_next("sendMessage", "unreachable", times=3)
    with pytest.raises(TelegramUnreachable):
        sender.call("sendMessage", {"chat_id": BOB, "text": "again"}, chat_id=BOB)


def test_a_reply_that_arrives_late_does_not_take_the_buttons_from_a_newer_scene(
    tg: FakeTelegram, clock: FakeClock
) -> None:
    from paracosm.core.actions import Action, Choice, Reply
    from paracosm.strings import Catalogue
    from paracosm.telegram.deliver import TelegramDeliverer

    deliverer = TelegramDeliverer(PacedSender(tg, clock), Catalogue())
    old_place = Bot(tg).send_message(ALICE, "…")["message_id"]
    new_place = Bot(tg).send_message(ALICE, "…")["message_id"]

    def scene(text: str) -> Reply:
        return Reply(kind="scene", text=text, choices=(Choice(key="1", label="Go on"),))

    def action(n: int) -> Action:
        return Action(id=f"a{n}", platform="telegram", player_id="pl_1", table_id="tb_1",
                      kind="typed", origin={"chat_id": ALICE})  # fmt: skip

    deliverer.finish(action(2), 2, {"chat_id": ALICE, "message_id": new_place}, scene("Now."))
    # The earlier turn's reply is delivered only now, into the place it was given at the time.
    deliverer.finish(action(1), 1, {"chat_id": ALICE, "message_id": old_place}, scene("Before."))
    messages = tg.chats[ALICE].messages
    assert "Before." in messages[old_place].text and messages[old_place].buttons() == []
    assert len(messages[new_place].buttons()) == 1  # the scene that is current keeps its own


def test_a_kept_choice_stays_only_on_the_scene_it_was_tapped_on(
    tg: FakeTelegram, clock: FakeClock
) -> None:
    from paracosm.core.actions import Action, Choice, Reply
    from paracosm.strings import Catalogue
    from paracosm.telegram.deliver import TelegramDeliverer

    def scene(text: str) -> Reply:
        return Reply(kind="scene", text=text, choices=(Choice(key="1", label="Go on"),))

    def tap(n: int, chat: int, on: int) -> Action:
        origin = {"chat_id": chat, "message_id": on, "tapped": "1  Go on"}
        return Action(id=f"a{n}", platform="telegram", player_id="pl_1", table_id="tb_1",
                      kind="tap", origin=origin)  # fmt: skip

    tg.add_group(GROUP)
    for chat in (ALICE, GROUP):
        deliverer = TelegramDeliverer(PacedSender(tg, clock), Catalogue())
        one, two, three, four, five = (
            Bot(tg).send_message(chat, "…")["message_id"] for _ in range(5)
        )
        place = tg.chats[chat].messages
        typed = Action(id="a0", platform="telegram", player_id="pl_1", table_id="tb_1",
                       kind="typed", origin={"chat_id": chat})  # fmt: skip
        gone = {"text": "1  Go on", "disabled": {}}
        deliverer.finish(typed, 1, {"chat_id": chat, "message_id": one}, scene("One."))
        deliverer.finish(tap(1, chat, one), 2, {"chat_id": chat, "message_id": two}, scene("Two."))
        # In a chat of one the scene keeps the choice. A table's buttons are everyone's.
        assert place[one].buttons() == ([gone] if chat == ALICE else [])
        # A tap on a message that is not the scene now left behind keeps nothing on it.
        deliverer.finish(tap(2, chat, one), 3, {"chat_id": chat, "message_id": three}, scene("3"))
        assert place[two].buttons() == []
        deliverer.finish(tap(3, chat, three), 5, {"chat_id": chat, "message_id": five}, scene("5"))
        assert place[three].buttons() == ([gone] if chat == ALICE else [])
        # A reply that comes late, into an older place, loses its own buttons: all of them.
        deliverer.finish(tap(4, chat, two), 4, {"chat_id": chat, "message_id": four}, scene("4"))
        assert "4" in place[four].text and place[four].buttons() == []
        assert len(place[five].buttons()) == 1 and "callback_data" in place[five].buttons()[0]


def test_the_stand_in_refuses_a_button_telegram_would_refuse(tg: FakeTelegram) -> None:
    bot = Bot(tg)
    place = bot.send_message(ALICE, "…")["message_id"]

    def edit(item: dict[str, object]) -> None:
        markup = {"inline_keyboard": [[item]]}
        tg.call(
            "editMessageReplyMarkup",
            {"chat_id": ALICE, "message_id": place, "reply_markup": markup},
        )

    edit({"text": "Go", "callback_data": "x", "style": "primary"})
    edit({"text": "Gone", "disabled": {}})
    for bad in (
        {"text": "No kind at all"},
        {"text": "Two kinds", "callback_data": "x", "url": "https://example.org"},
        {"text": "A colour Telegram has not", "callback_data": "x", "style": "gold"},
    ):
        with pytest.raises(TelegramError):
            edit(bad)


def test_with_a_web_build_a_scene_in_a_private_chat_has_a_button_that_opens_the_table(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n[api]\nsite = "https://play.example"\n')
    services = build_services(load_config(path, home=home), clock)
    try:
        bench = make_bench(services, confirmed=[111])
        bench.tg.add_user(111, "Alice")
        bench.tg.add_group(-900, "The Table")
        bench.say(111, 111, "/start")
        bench.tap(111, 111, 0)
        last = bench.scenes(111)[-1].buttons()[-1]
        assert last == {"text": "🗺 Map, sheet and quest log",
                        "web_app": {"url": "https://play.example/table"}}  # fmt: skip
        # The story's own choices are still the first buttons, and still work.
        bench.tap(111, 111, 0)
        assert bench.state(111).turn == 1
        # Telegram allows that kind of button only in a private chat: a table has none.
        bench.say(-900, 111, "/start")
        assert not any("web_app" in b for m in bench.tg.bot_messages(-900) for b in m.buttons())
    finally:
        services.close()


def test_a_groups_scene_links_to_its_table_only_if_the_bot_has_a_main_mini_app(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n[api]\nsite = "https://play.example"\n')
    for has_one in (False, True):
        services = build_services(load_config(path, home=home / str(has_one)), clock)
        try:
            tg = FakeTelegram(clock)
            if has_one:
                tg.me["has_main_web_app"] = True  # set by the maker, in BotFather
            bench = make_bench(services, tg=tg, confirmed=[111])
            bench.tg.add_user(111, "Alice")
            bench.tg.add_group(-900, "The Table")
            open_table(bench, host=111, chat=-900)
            press(bench, 111, "Begin the story", -900)
            buttons = bench.scenes(-900)[-1].buttons()
            links = [b for b in buttons if "url" in b]
            assert not any("web_app" in b for b in buttons)
            if not has_one:
                assert links == []
                continue
            table = services.identities.find_table("telegram", -900)
            assert table is not None
            link = f"https://t.me/paracosm_test_bot?startapp={table.id}"
            assert links == [{"text": "🗺 Map, sheet and quest log", "url": link}]
            # The table's own choices are still there and still work: with one player
            # seated, their move is the whole round.
            press(bench, 111, "Climb to the lamp room", -900)
            assert bench.state(-900).turn == 1 and len(bench.scenes(-900)) == 2
            assert [b for b in bench.scenes(-900)[-1].buttons() if "url" in b] == links
        finally:
            services.close()
