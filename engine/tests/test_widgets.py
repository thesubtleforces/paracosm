"""The roll, drawn in a chat: a widget above its scene, tried by the maker before anyone
else is sent one, and never in the way of the scene it belongs to."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from typing import Any

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.admin import cli, settings
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config
from paracosm.core.actions import Action, Reply
from paracosm.strings import Catalogue
from paracosm.telegram.client import Bot, TelegramError
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.fake import FakeTelegram
from paracosm.telegram.render import render_rich, render_text, roll_bar
from paracosm.telegram.sender import PacedSender
from paracosm.telegram.widgets import (
    MAX_HTML,
    MAX_PACKED,
    MAX_STATE,
    SAMPLE_ROLLS,
    packed_size,
    roll_html,
    roll_message,
    roll_state,
)
from test_party import GROUP as TABLE
from test_party import begin, press, seat_users, table_library

ALICE, BOB, GROUP = 111, 222, -5001
LINE = "🎲 Search the keeper's quarters: needed 9, rolled 15. It works, cleanly."
# That roll as a bar: five faces that fail, three that work at a cost, and the die on 15.
BAR = "░░░░░▒▒▒▓▓▓▓▓▓█▓▓▓▓▓"


def bench_with(services: Services, kinds: tuple[str, ...] = ("roll_drawn",)) -> Bench:
    bench = make_bench(services, allow=[ALICE, BOB, GROUP], dice=FixedDice([15] * 8))
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(BOB, "Bob")
    bench.frontend.deliverer.wants = lambda kind, chat_id: kind in kinds
    return bench


def rolled_turn(bench: Bench, chat: int = ALICE) -> None:
    bench.say(chat, chat, "/start")
    bench.tap(chat, chat, 0)  # the first story on the shelf
    bench.tap(chat, chat, 1)  # "Search the keeper's quarters": wits, routine


def widgets(bench: Bench, chat: int = ALICE) -> list[Any]:
    return [m for m in bench.tg.bot_messages(chat) if m.widget]


# -- the drawing itself ----------------------------------------------------------------------


def test_the_rolls_drawing_is_within_what_telegram_takes() -> None:
    html = roll_html()
    assert len(html.encode("utf-8")) <= MAX_HTML and packed_size(html) <= MAX_PACKED
    assert "\x00" not in html
    # A widget has no network, no fonts of its own and no keyboard, and Telegram stops one
    # that makes more than sixteen things see-through at once: the bar alone has twenty.
    for never in ("fetch(", "http", "@font-face", "opacity", "vh;", "<input", "<img"):
        assert never not in html, never
    assert "TelegramWidget" in html and "prefers-reduced-motion" in html
    # It carries no words: they are the caption under it.
    assert "Needed" not in html and "rolled" not in html


def test_the_drawing_is_told_four_numbers_and_nothing_else() -> None:
    roll = {"what": "Search", "stat": "Wits", "chance": 75, "rolled": 15, "rolled_text": "15",
            "needed": 9, "works_from": 6, "works": True, "verdict": "it works"}  # fmt: skip
    assert json.loads(roll_state(roll)) == {"n": 9, "f": 6, "r": 15, "k": 1}
    assert json.loads(roll_state({**roll, "rolled": 3, "works": False}))["k"] == 0
    message = roll_message(roll, "a line")
    assert message["html"] == roll_html() and message["caption"] == "a line"
    assert len(message["chat_data"].encode("utf-8")) <= MAX_STATE
    assert message["disable_notification"] is True  # the scene is what a phone should say


# -- in play -----------------------------------------------------------------------------------


def test_a_roll_is_drawn_above_its_scene_with_its_line_of_words_under_it(
    services: Services,
) -> None:
    bench = bench_with(services)
    rolled_turn(bench)
    (drawn,) = widgets(bench)
    scene = bench.scenes(ALICE)[-1]
    assert drawn.message_id < scene.message_id  # the roll stands over the scene it led to
    assert drawn.text == LINE
    assert json.loads(drawn.widget["chat_data"]) == {"n": 9, "f": 6, "r": 15, "k": 1}
    assert drawn.widget["html"] == roll_html()
    # The scene does not say the roll again, and is otherwise the scene it was.
    assert "🎲" not in scene.text and "1 of 2 lamp faults found" in scene.text
    assert any("callback_data" in b for b in scene.buttons())
    # One scene, one drawing, and no placeholder left standing anywhere.
    working = bench.services.strings.t("system.working")
    assert all(m.text != working for m in bench.tg.bot_messages(ALICE))
    assert len([m for m in bench.scenes(ALICE) if "lamp faults found" in m.text]) == 2


def test_nothing_is_drawn_until_the_game_is_told_to(services: Services) -> None:
    bench = bench_with(services, kinds=())
    rolled_turn(bench)
    assert widgets(bench) == [] and LINE in bench.scenes(ALICE)[-1].text
    assert all(method != "sendWidget" for method, _ in bench.tg.calls)


@pytest.mark.parametrize("trouble", ["older", "switched off", "timeout", "unreachable"])
def test_a_roll_telegram_will_not_draw_is_said_in_words_as_before(
    services: Services, trouble: str
) -> None:
    bench = bench_with(services)
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)
    if trouble == "older":
        bench.tg.knows_widgets = False
    elif trouble == "switched off":  # Telegram as it is since 13 November 2026
        bench.tg.takes_widgets = False
    else:
        bench.tg.fail_next("sendWidget", "timeout_before" if trouble == "timeout" else trouble)
    before = len(bench.scenes(ALICE))
    bench.tap(ALICE, ALICE, 1)
    assert widgets(bench) == []
    assert len(bench.scenes(ALICE)) == before + 1 and LINE in bench.scenes(ALICE)[-1].text


def test_a_drawn_roll_with_no_new_place_for_its_scene_loses_nothing(services: Services) -> None:
    bench = bench_with(services)
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)
    before = len(bench.scenes(ALICE))
    # The turn's own placeholder is sent first and goes through. The one the scene is to
    # have under the drawing fails, however often it is tried.
    bench.tg.fail_next("sendMessage", "goes through")
    bench.tg.fail_next("sendMessage", "server", times=8)
    bench.tap(ALICE, ALICE, 1)
    assert len(widgets(bench)) == 1
    scenes = bench.scenes(ALICE)
    assert len(scenes) == before + 1 and "1 of 2 lamp faults found" in scenes[-1].text
    assert "🎲" not in scenes[-1].text  # the drawing above or below it says the roll


def test_a_table_is_never_sent_a_drawing(services: Services) -> None:
    """Telegram takes a widget in a private chat only, and a table's rolls are several."""
    bench = make_bench(services, allow=[TABLE], worlds=table_library(), dice=FixedDice([13, 6, 3]))
    seat_users(bench)
    bench.frontend.deliverer.wants = lambda kind, chat_id: True
    begin(bench, BOB)
    press(bench, ALICE, "Climb to the lamp room")
    press(bench, BOB, "Search the keeper's quarters")
    assert any("🎲 Mira Voss, climb" in m.text for m in bench.tg.bot_messages(TABLE))
    assert all(method != "sendWidget" for method, _ in bench.tg.calls)


def test_showing_the_dice_never_fails_whatever_telegram_does() -> None:
    """The reveal is a flourish. Whatever becomes of the drawing, the turn is told nothing
    went wrong, and is left with a place its scene can go to."""
    clock = FakeClock()
    tg = FakeTelegram(clock)
    tg.add_user(ALICE, "Alice")
    tg.add_group(TABLE)
    deliverer = TelegramDeliverer(PacedSender(tg, clock), Catalogue())
    deliverer.wants = lambda kind, chat_id: True
    roll = SAMPLE_ROLLS[0][0]

    def turn(chat: int) -> tuple[Action, dict[str, Any]]:
        place = Bot(tg).send_message(chat, "…")["message_id"]
        action = Action(id=f"a{place}", platform="telegram", player_id="pl_1",
                        table_id="tb_1", kind="tap", origin={"chat_id": chat})  # fmt: skip
        return action, {"chat_id": chat, "message_id": place}

    # A table is never sent a drawing, even if a roll's numbers were handed over for one.
    action, delivery = turn(TABLE)
    deliverer.progress(action, delivery, LINE, roll)
    assert all(method != "sendWidget" for method, _ in tg.calls)
    assert LINE in tg.chats[TABLE].messages[delivery["message_id"]].text  # said in words

    # A drawing Telegram refuses: the words are put in the turn's place, as they were.
    tg.knows_widgets = False
    action, delivery = turn(ALICE)
    first = delivery["message_id"]
    deliverer.progress(action, delivery, LINE, roll)
    assert delivery == {"chat_id": ALICE, "message_id": first}
    assert LINE in tg.chats[ALICE].messages[first].text

    # A drawing that went out, and no new place to be had under it: the first one stands.
    tg.knows_widgets = True
    action, delivery = turn(ALICE)
    first = delivery["message_id"]
    tg.fail_next("sendMessage", "server", times=8)
    deliverer.progress(action, delivery, LINE, roll)
    assert delivery == {"chat_id": ALICE, "message_id": first, "roll_drawn": True}
    assert not tg.chats[ALICE].messages[first].deleted


# -- who is sent one -----------------------------------------------------------------------------


def test_the_maker_tries_a_new_kind_of_message_before_anyone_else_is_sent_one() -> None:
    def tries(mode: str | None) -> tuple[bool, bool]:
        telegram = {} if mode is None else {"roll_drawn": mode}
        config = build_config({"access": {"owner_telegram_id": 111}, "telegram": telegram})
        return config.tries("roll_drawn", 111), config.tries("roll_drawn", 222)

    assert tries(None) == (False, False)  # nothing new until it is asked for
    assert tries("off") == (False, False)
    assert tries("maker") == (True, False)
    assert tries("all") == (True, True)
    with pytest.raises(ConfigError, match="telegram.roll_drawn must be off, maker or all"):
        build_config({"telegram": {"roll_drawn": "yes"}})
    # A game that does not know its maker draws for nobody on "maker".
    nobody = build_config({"telegram": {"roll_drawn": "maker"}})
    assert not nobody.tries("roll_drawn", 111)


def test_the_running_game_takes_its_word_from_the_settings(services: Services) -> None:
    asked = replace(
        services,
        config=replace(
            services.config,
            owner_telegram_id=ALICE,
            raw={**services.config.raw, "telegram": {"roll_drawn": "maker"}},
        ),
    )
    bench = make_bench(asked, allow=[ALICE, BOB], dice=FixedDice([15] * 8))
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(BOB, "Bob")
    rolled_turn(bench, ALICE)
    rolled_turn(bench, BOB)
    assert len(widgets(bench, ALICE)) == 1 and widgets(bench, BOB) == []
    assert "🎲" in bench.scenes(BOB)[-1].text


# -- the roll's bar, in a chat that Telegram sends no drawing to ---------------------------------
#
# Review 15, 29 December 2026. Telegram takes a drawn roll from no ordinary bot for now, and
# the maker chose a bar in the roll's own line meanwhile: the die's twenty faces in ordinary
# characters, as the app draws them.


def test_a_bar_is_the_dies_twenty_faces_with_the_one_it_fell_on() -> None:
    assert roll_bar({"needed": 9, "works_from": 6, "rolled": 15}) == BAR
    assert len(BAR) == 20
    # Where the die fell is always the solid one, in whichever part of the bar it is.
    assert roll_bar({"needed": 9, "works_from": 6, "rolled": 3}) == "░░█░░▒▒▒▓▓▓▓▓▓▓▓▓▓▓▓"
    assert roll_bar({"needed": 9, "works_from": 6, "rolled": 7}) == "░░░░░▒█▒▓▓▓▓▓▓▓▓▓▓▓▓"
    assert roll_bar({"needed": 9, "works_from": 6, "rolled": 9}) == "░░░░░▒▒▒█▓▓▓▓▓▓▓▓▓▓▓"
    # A task only a twenty does cleanly, and one that nothing but a one fails.
    assert roll_bar({"needed": 20, "works_from": 17, "rolled": 20}) == "░" * 16 + "▒▒▒█"
    assert roll_bar({"needed": 2, "works_from": 2, "rolled": 1}) == "█" + "▓" * 19
    # The three sample rolls the maker is sent.
    assert [roll_bar(roll) for roll, _ in SAMPLE_ROLLS] == [
        "░░░░░▒▒▒▓▓▓▓▓▓▓█▓▓▓▓",
        "░░░░░░░░▒█▒▓▓▓▓▓▓▓▓▓",
        "░░█░░░░░░░░▒▒▒▓▓▓▓▓▓",
    ]
    # Anything that is not a roll's numbers has no bar: one is never made up.
    for nothing in (None, {}, "a roll", {"needed": 9, "works_from": 6}, {"needed": "x"},
                    {"needed": 9, "works_from": 6, "rolled": 0},
                    {"needed": 9, "works_from": 6, "rolled": 21}):  # fmt: skip
        assert roll_bar(nothing) == ""


def test_a_roll_has_its_bar_under_its_words_where_the_maker_asked_for_it(
    services: Services,
) -> None:
    bench = bench_with(services, kinds=())
    bench.frontend.deliverer.wants = lambda kind, chat_id: kind == "roll_bar" and chat_id == ALICE
    rolled_turn(bench, ALICE)
    scene = bench.scenes(ALICE)[-1]
    # On the line under the roll's words, upright, and over the scene.
    assert scene.text.startswith(f"<i>{LINE}</i>\n{BAR}\n\n")
    assert scene.text.count("█") == 1 and widgets(bench) == []
    # While the scene was being written, the waiting line showed the roll the same way.
    assert f"<i>{LINE}</i>\n{BAR}" in scene.history
    # A chat that is not sent it has none, anywhere: as every chat has, as the game ships.
    rolled_turn(bench, BOB)
    assert LINE in bench.scenes(BOB)[-1].text
    for message in bench.tg.bot_messages(BOB):
        assert not set("░▒▓█") & set(message.text + "".join(message.history))


@pytest.mark.parametrize("taken", [True, False])
def test_a_drawing_telegram_takes_stands_in_place_of_the_words_and_the_bar(
    services: Services, taken: bool
) -> None:
    bench = bench_with(services, kinds=("roll_drawn", "roll_bar"))
    bench.tg.takes_widgets = taken  # False: Telegram as it is since 13 November 2026
    rolled_turn(bench)
    scene = bench.scenes(ALICE)[-1]
    if taken:
        assert len(widgets(bench)) == 1 and not set("░▒▓█") & set(scene.text)
    else:
        # The roll is said in words, and its bar is under them.
        assert widgets(bench) == [] and scene.text.startswith(f"<i>{LINE}</i>\n{BAR}\n\n")


def test_a_tables_rolls_have_no_bar(services: Services) -> None:
    """A table's rolls are several to a round: a bar under each would bury the scene."""
    table = make_bench(services, allow=[TABLE], worlds=table_library(), dice=FixedDice([13, 6, 3]))
    seat_users(table)
    table.frontend.deliverer.wants = lambda kind, chat_id: True
    begin(table, BOB)
    press(table, ALICE, "Climb to the lamp room")
    press(table, BOB, "Search the keeper's quarters")
    said = [m.text + "".join(m.history) for m in table.tg.bot_messages(TABLE)]
    assert any("🎲 Mira Voss, climb" in text for text in said)
    assert not any(set("░▒▓█") & set(text) for text in said)


def test_the_bar_is_a_setting_tried_in_the_makers_own_chat_first(services: Services) -> None:
    asked = replace(
        services,
        config=replace(
            services.config,
            owner_telegram_id=ALICE,
            raw={**services.config.raw, "telegram": {"roll_bar": "maker"}},
        ),
    )
    bench = make_bench(asked, allow=[ALICE, BOB], dice=FixedDice([15] * 8))
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(BOB, "Bob")
    rolled_turn(bench, ALICE)
    rolled_turn(bench, BOB)
    assert BAR in bench.scenes(ALICE)[-1].text
    assert LINE in bench.scenes(BOB)[-1].text and BAR not in bench.scenes(BOB)[-1].text
    assert not any(BAR in "".join(m.history) for m in bench.tg.bot_messages(BOB))
    # It is a setting like the others of its kind, and one command's to change.
    assert "telegram.roll_bar" in settings.known()
    assert build_config({"telegram": {"roll_bar": "all"}}).tries("roll_bar", BOB)
    assert not build_config({}).tries("roll_bar", BOB)
    with pytest.raises(ConfigError, match="telegram.roll_bar"):
        build_config({"telegram": {"roll_bar": "sometimes"}})


def test_the_bar_is_set_in_each_way_a_scene_is_and_explained_with_the_first_roll() -> None:
    roll = {"needed": 9, "works_from": 6, "rolled": 15, "works": True}
    scene = Reply(kind="scene", text="The lamp room is cold.", dice_line=LINE, extra={"roll": roll})
    assert render_text(scene, True).startswith(f"<i>{LINE}</i>\n{BAR}\n\n")
    assert BAR not in render_text(scene) and BAR not in render_rich(scene)
    # In a scene set as one rich message it is a line of its own under the roll's.
    assert f"<p><i>{LINE}</i></p><p>{BAR}</p>" in render_rich(scene, True).replace("\n", "")
    # A scene with no roll, or whose roll's numbers did not come with it, has no bar.
    assert BAR[0] not in render_text(replace(scene, dice_line=""), True)
    assert BAR[0] not in render_text(replace(scene, extra={}), True)
    assert BAR[0] not in render_rich(replace(scene, extra={}), True)

    # The first roll explains itself once, and where there is a bar, the bar with it.
    clock = FakeClock()
    tg = FakeTelegram(clock)
    tg.add_user(ALICE, "Alice")
    tg.add_user(BOB, "Bob")
    strings = Catalogue()
    deliverer = TelegramDeliverer(PacedSender(tg, clock), strings)
    deliverer.wants = lambda kind, chat_id: kind == "roll_bar" and chat_id == ALICE
    explained = replace(scene, hint=strings.t("hint.dice"))
    legend = "The bar under a roll is the die's twenty faces: the pale ones fail, the dark ones "
    for chat, with_bar in ((ALICE, True), (BOB, False)):
        place = Bot(tg).send_message(chat, "…")["message_id"]
        action = Action(id=f"a{chat}", platform="telegram", player_id="pl_1",
                        table_id="tb_1", kind="tap", origin={"chat_id": chat})  # fmt: skip
        deliverer.finish(action, 1, {"chat_id": chat, "message_id": place}, explained)
        text = tg.chats[chat].messages[place].text
        assert strings.t("hint.dice") in text
        assert (legend in text) is with_bar and (BAR in text) is with_bar
    # Another hint is left as it is, bar or none.
    place = Bot(tg).send_message(ALICE, "…")["message_id"]
    action = Action(id="a9", platform="telegram", player_id="pl_1",
                    table_id="tb_1", kind="tap", origin={"chat_id": ALICE})  # fmt: skip
    other = replace(scene, hint=strings.t("hint.tap"))
    deliverer.finish(action, 2, {"chat_id": ALICE, "message_id": place}, other)
    assert BAR in tg.chats[ALICE].messages[place].text
    assert legend not in tg.chats[ALICE].messages[place].text
    # And a scene the game sets as one rich message has its bar in it.
    deliverer.wants = lambda kind, chat_id: kind in ("roll_bar", "rich_scenes")
    place = Bot(tg).send_message(ALICE, "…")["message_id"]
    action = Action(id="a10", platform="telegram", player_id="pl_1",
                    table_id="tb_1", kind="tap", origin={"chat_id": ALICE})  # fmt: skip
    deliverer.finish(action, 3, {"chat_id": ALICE, "message_id": place}, scene)
    rich = [m for m in tg.bot_messages(ALICE) if m.rich][-1]
    assert f"<p><i>{LINE}</i></p>" in rich.text and f"<p>{BAR}</p>" in rich.text
    # A roll that was drawn above its scene has neither its words nor its bar in the scene,
    # so the first roll's explanation says nothing of a bar that is not there.
    deliverer.wants = lambda kind, chat_id: kind == "roll_bar"
    place = Bot(tg).send_message(ALICE, "…")["message_id"]
    action = Action(id="a11", platform="telegram", player_id="pl_1",
                    table_id="tb_1", kind="tap", origin={"chat_id": ALICE})  # fmt: skip
    drawn = {"chat_id": ALICE, "message_id": place, "roll_drawn": True}
    deliverer.finish(action, 4, drawn, explained)
    text = tg.chats[ALICE].messages[place].text
    assert strings.t("hint.dice") in text and legend not in text and BAR not in text
    # A table is sent no bar, even for a round in which one roll was all there was.
    tg.add_group(TABLE)
    deliverer.wants = lambda kind, chat_id: True
    place = Bot(tg).send_message(TABLE, "…")["message_id"]
    action = Action(id="a12", platform="telegram", player_id="pl_1",
                    table_id="tb_2", kind="tap", origin={"chat_id": TABLE})  # fmt: skip
    delivery = {"chat_id": TABLE, "message_id": place}
    deliverer.progress(action, delivery, LINE, roll)
    assert tg.chats[TABLE].messages[place].text == f"<i>{LINE}</i>"
    deliverer.finish(action, 5, delivery, explained)
    text = tg.chats[TABLE].messages[place].text
    assert LINE in text and BAR not in text and legend not in text


# -- the stand-in holds a widget to Telegram's limits --------------------------------------------


def test_the_stand_in_refuses_a_widget_telegram_would_refuse() -> None:
    tg = FakeTelegram(FakeClock())
    tg.add_user(ALICE, "Alice")
    tg.add_group(GROUP)
    good = {"chat_id": ALICE, **roll_message(SAMPLE_ROLLS[0][0], "a line")}
    assert tg.call("sendWidget", good)["widget"]["chat_data"]
    dice = random.Random(7)
    noise = "".join(dice.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(9000))
    for bad in (
        {**good, "chat_id": GROUP},  # private chats only, in the autumn of 2026
        {**good, "html": ""},
        {**good, "html": "<p>" + noise + "</p>"},  # 9 KB that will not pack into 4
        {**good, "html": "x" * 40_000},  # packs small, and is still over 32 KB
        {**good, "chat_data": "x" * 1_025},
        {**good, "caption": "x" * 1_025},
    ):
        with pytest.raises(TelegramError):
            tg.call("sendWidget", bad)
    tg.knows_widgets = False
    with pytest.raises(TelegramError, match="method not found"):
        tg.call("sendWidget", good)


# -- one command sends the maker a sample ----------------------------------------------------------


def test_one_command_sends_the_maker_three_rolls_and_changes_nothing(
    services: Services, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made: list[FakeTelegram] = []

    class Telegram:
        def __init__(self, token: str, base: str = "") -> None:
            self.fake = made[0] if made else FakeTelegram(FakeClock())
            if not made:
                self.fake.add_user(ALICE, "Alice")
                made.append(self.fake)

        def call(self, method: str, params: Any = None, *, timeout: float = 15.0) -> Any:
            return self.fake.call(method, params)

    monkeypatch.setattr(cli, "BotAPI", Telegram)
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", "123:the-bots-own")
    asked = cli.build_parser().parse_args(["try", "roll"])
    owned = replace(services, config=replace(services.config, owner_telegram_id=ALICE))

    # First the roll with a bar under its words, which Telegram takes from any bot. Then
    # the roll as a drawing, where Telegram takes one.
    barred = (
        "Sent three rolls to your chat with the bot, each with a bar under its words: one that "
        "works, one that is close and one that fails. The bar is the die's twenty faces: the "
        "pale ones fail, the middle ones work at a cost, the dark ones work, and the solid one "
        "is where the die fell. Nothing is changed. If you want it under every roll: paracosm "
        "set telegram.roll_bar maker in your own chat alone paracosm set telegram.roll_bar all "
        "in every private chat paracosm set telegram.roll_bar off as it is now"
    )
    assert cli.cmd_try(asked, owned) == 0
    sent = made[0].bot_messages(ALICE)
    assert [m.text for m in sent[:3]] == [
        f"<i>{line}</i>\n{roll_bar(roll)}" for roll, line in SAMPLE_ROLLS
    ]
    assert not any(m.widget for m in sent[:3])
    asked_for = [args for method, args in made[0].calls if method == "sendMessage"][:3]
    assert [args.get("parse_mode") for args in asked_for] == ["HTML"] * 3
    drawn = [m for m in sent if m.widget]
    assert drawn == sent[3:] and [m.text for m in drawn] == [line for _, line in SAMPLE_ROLLS]
    assert [json.loads(m.widget["chat_data"])["k"] for m in drawn] == [1, 1, 0]
    said = " ".join(capsys.readouterr().out.split())
    assert said.startswith(barred + " Telegram took the roll as a drawing too: three more are")
    assert "paracosm set telegram.roll_drawn maker" in said
    assert "roll_" not in str(owned.config.raw.get("telegram", {}))  # nothing is changed

    made[0].knows_widgets = False  # a Telegram that will not have a drawing says so, in its words
    assert cli.cmd_try(asked, owned) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert (
        said
        == barred
        + " Telegram would not take a roll as a drawing. It said: Not Found: method not found"
    )

    # Telegram as the maker met it on 29 December 2026: it takes a drawing from no ordinary
    # bot. That is said for what it is, and not as something wrong with this bot. The rolls
    # with a bar are sent all the same.
    made[0].knows_widgets, made[0].takes_widgets = True, False
    before = len(made[0].bot_messages(ALICE))
    assert cli.cmd_try(asked, owned) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert said == barred + (
        " The roll as a drawing is still not to be had. Telegram is not taking one from any "
        "ordinary bot at the moment: it switched them off for every bot on 13 November 2026 "
        "and has not said when they come back. Nothing is wrong with your bot, and there is "
        "nothing to apply for or to set. This command tries it each time it is run, and says "
        "so when Telegram takes it."
    )
    new = made[0].bot_messages(ALICE)[before:]
    assert len(new) == 3 and not any(m.widget for m in new)
    # A drawing Telegram could not be reached for leaves the rolls with a bar sent too.
    made[0].takes_widgets = True
    made[0].fail_next("sendWidget", "unreachable")
    assert cli.cmd_try(asked, owned) == 0
    assert "could not be reached for the roll as a drawing" in capsys.readouterr().out
    # Where not even a roll with a bar goes out, nothing was sent, and that is said.
    made[0].fail_next("sendMessage", "unreachable")
    assert cli.cmd_try(asked, owned) == 1
    assert capsys.readouterr().out.strip() == (
        "Telegram could not be reached just now. Nothing is changed; try again."
    )
    made[0].fail_next("sendMessage", "server")
    assert cli.cmd_try(asked, owned) == 1
    said = capsys.readouterr().out
    assert "Telegram would not take a roll with a bar. It said: " in said
    assert "Sent three rolls" not in said

    assert cli.cmd_try(asked, services) == 2  # a game that does not know whose chat to use
    assert "does not know which chat is yours" in capsys.readouterr().err
