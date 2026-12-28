"""At a table, what one player asks about themselves is asked and answered where only
they can see it. What the table shares stays in front of the table."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.admin import doctor as doctoring
from paracosm.app import Services
from paracosm.config import ConfigError, build_config
from paracosm.telegram.fake import FakeTelegram
from paracosm.telegram.router import route
from test_party import ALICE, BOB, GROUP, begin, seat_users, table_library


@pytest.fixture
def bench(services: Services) -> Bench:
    bench = make_bench(services, allow=[GROUP], worlds=table_library())
    seat_users(bench)
    begin(bench, BOB)
    return bench


def table_sees(bench: Bench) -> list[str]:
    return [m.text for m in bench.tg.bot_messages(GROUP)]


def alone(bench: Bench, user: int) -> list[Any]:
    return bench.tg.private_messages(GROUP, user)


def sent_privately(bench: Bench) -> list[dict[str, Any]]:
    return [
        args for method, args in bench.tg.calls
        if method == "sendMessage" and args.get("ephemeral_message_parameters")
    ]  # fmt: skip


# -- asked in private, answered in private ---------------------------------------------------


def test_a_players_own_sheet_is_shown_to_them_and_to_nobody_else(bench: Bench) -> None:
    before = table_sees(bench)
    scene_buttons = bench.scenes(GROUP)[-1].buttons()
    asked = bench.tg.user_says(GROUP, ALICE, "/sheet", ephemeral=True)
    assert asked is not None
    bench.pump()

    (answer,) = alone(bench, ALICE)
    assert "Mira Voss" in answer.text  # her own hero's sheet
    assert alone(bench, BOB) == []
    assert table_sees(bench) == before  # not the answer, and no "working on it" either
    (call,) = sent_privately(bench)
    assert call["ephemeral_message_parameters"] == {"receiver_user_id": ALICE}
    assert call["reply_parameters"] == {
        "ephemeral_message_id": asked["message"]["ephemeral_message_id"]
    }
    # Nothing else at the table is touched: the scene keeps its buttons, nothing is pinned.
    assert bench.scenes(GROUP)[-1].buttons() == scene_buttons
    assert all(method != "pinChatMessage" for method, _ in bench.tg.calls[-3:])


def test_a_report_made_in_private_stays_private_to_its_last_word(bench: Bench) -> None:
    before = table_sees(bench)
    bench.say(GROUP, ALICE, "/report", ephemeral=True)
    (card,) = alone(bench, ALICE)
    assert len(card.buttons()) == 2  # with the scene, or without
    # The button under a private answer is hers alone, and so is what it leads to.
    bench.tg.user_taps(GROUP, ALICE, card.message_id, card.buttons()[0]["callback_data"])
    bench.pump()
    card, thanks = alone(bench, ALICE)
    assert thanks.text and thanks.text != card.text
    assert table_sees(bench) == before and alone(bench, BOB) == []
    last = sent_privately(bench)[-1]
    assert set(last["ephemeral_message_parameters"]) == {"callback_query_id"}
    assert "reply_parameters" not in last
    assert len(bench.services.desk.items()) == 1  # and the report reached the maker


@pytest.mark.parametrize("command", ["help", "terms", "privacy"])
def test_the_help_the_terms_and_the_privacy_note_are_for_whoever_asked(
    bench: Bench, command: str
) -> None:
    before = table_sees(bench)
    bench.say(GROUP, BOB, f"/{command}", ephemeral=True)
    assert len(alone(bench, BOB)) == 1 and alone(bench, ALICE) == []
    assert table_sees(bench) == before


# -- and everything else as it was -----------------------------------------------------------


def test_a_command_sent_in_front_of_the_table_is_answered_in_front_of_it(bench: Bench) -> None:
    """An older app sends every command where all can see. The answer goes there too."""
    before = len(table_sees(bench))
    bench.say(GROUP, ALICE, "/sheet")
    assert len(table_sees(bench)) == before + 1 and "Mira Voss" in table_sees(bench)[-1]
    assert alone(bench, ALICE) == [] and sent_privately(bench) == []


def test_an_answer_telegram_will_not_send_privately_goes_out_as_it_used_to(bench: Bench) -> None:
    before = len(table_sees(bench))
    bench.tg.user_says(GROUP, ALICE, "/sheet", ephemeral=True)
    bench.tg.knows_ephemeral = False  # it took the question and will not take the answer
    bench.pump()
    assert alone(bench, ALICE) == []
    assert len(table_sees(bench)) == before + 1 and "Mira Voss" in table_sees(bench)[-1]


def test_fifteen_seconds_is_all_telegram_gives_a_private_answer() -> None:
    from paracosm.clock import FakeClock
    from paracosm.telegram.client import TelegramError

    clock = FakeClock()
    tg = FakeTelegram(clock)
    tg.add_user(ALICE, "Alice")
    tg.add_user(BOB, "Bob")
    tg.add_group(GROUP)
    asked = tg.user_says(GROUP, ALICE, "/sheet", ephemeral=True)
    assert asked is not None
    told = {
        "chat_id": GROUP,
        "text": "yours",
        "ephemeral_message_parameters": {"receiver_user_id": ALICE},
        "reply_parameters": {"ephemeral_message_id": asked["message"]["ephemeral_message_id"]},
    }
    assert tg.call("sendMessage", told)["receiver_user"]["id"] == ALICE
    with pytest.raises(TelegramError):  # nobody is told what somebody else asked
        tg.call("sendMessage", {**told, "ephemeral_message_parameters": {"receiver_user_id": BOB}})
    clock.advance(16)
    with pytest.raises(TelegramError, match="EXPIRED"):
        tg.call("sendMessage", told)


# -- the router ---------------------------------------------------------------------------------


def test_the_router_says_where_a_private_question_came_from() -> None:
    def message(extra: dict[str, Any]) -> dict[str, Any]:
        return {
            "update_id": 1,
            "message": {
                "message_id": 7, "chat": {"id": GROUP, "type": "supergroup"},
                "from": {"id": ALICE, "first_name": "Alice"}, "text": "/sheet", **extra,
            },
        }  # fmt: skip

    seen = route(message({}), bot_id=1, bot_username="bot")
    hidden = route(message({"ephemeral_message_id": 41}), bot_id=1, bot_username="bot")
    assert seen.data["ephemeral"] is None and hidden.data["ephemeral"] == 41
    tap = {
        "update_id": 2,
        "callback_query": {
            "id": "cb1", "from": {"id": ALICE, "first_name": "Alice"}, "data": "c1:0:report:with",
            "message": {"chat": {"id": GROUP, "type": "supergroup"}, "ephemeral_message_id": 42},
        },
    }  # fmt: skip
    assert route(tap, bot_id=1, bot_username="bot").data["ephemeral"] == 42


# -- the table's menu says which commands are a player's own ---------------------------------------


def marked(tg: FakeTelegram, scope: str) -> list[str]:
    return [c["command"] for c in tg.commands.get(scope, []) if c.get("is_ephemeral")]


def test_the_tables_menu_marks_a_players_own_commands_and_no_others(services: Services) -> None:
    tg = FakeTelegram(services.clock)
    doctoring.Doctor(services, env={}, bot_call=tg.call).bot(fix=True)
    assert marked(tg, "all_group_chats") == ["sheet", "report", "help", "terms", "privacy"]
    assert marked(tg, "all_private_chats") == []  # in a chat of one, everything is one's own
    shared = {c["command"] for c in tg.commands["all_group_chats"]} - set(
        marked(tg, "all_group_chats")
    )
    assert {"quests", "recap", "rolls", "look", "table"} <= shared

    # The maker can turn it off, and the next fix takes the marks away again.
    off = replace(
        services,
        config=replace(
            services.config,
            raw={**services.config.raw, "telegram": {"private_answers": False}},
        ),
    )
    looked = doctoring.Doctor(off, env={}, bot_call=tg.call)
    looked.bot()
    assert {c.name: c.status for c in looked.checks}["command menu"] == doctoring.WARN
    doctoring.Doctor(off, env={}, bot_call=tg.call).bot(fix=True)
    assert marked(tg, "all_group_chats") == []
    with pytest.raises(ConfigError, match="telegram.private_answers must be true or false"):
        build_config({"telegram": {"private_answers": "yes"}})


def test_a_telegram_that_does_not_say_the_marks_back_is_not_set_again_and_again(
    services: Services,
) -> None:
    tg = FakeTelegram(services.clock)
    tg.knows_ephemeral = False  # it takes the menu and forgets which commands were marked

    def sets() -> int:
        return len([m for m, _ in tg.calls if m == "setMyCommands"])

    doctoring.Doctor(services, env={}, bot_call=tg.call).bot(fix=True)
    assert sets() == 2  # the private chats' menu and the tables'
    again = doctoring.Doctor(services, env={}, bot_call=tg.call)
    again.bot(fix=True)
    assert sets() == 2
    assert {c.name: c.status for c in again.checks}["command menu"] == doctoring.PASS
    # A menu somebody changed by hand is still seen for what it is.
    tg.commands["all_group_chats"] = tg.commands["all_group_chats"][:-1]
    changed = doctoring.Doctor(services, env={}, bot_call=tg.call)
    changed.bot()
    assert {c.name: c.status for c in changed.checks}["command menu"] == doctoring.WARN
