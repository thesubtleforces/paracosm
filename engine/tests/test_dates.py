"""A date said to a player: Telegram's own date in a chat, shown by each reader's own
clock, and the game's plain words for it everywhere else."""

from __future__ import annotations

import io
import secrets
from pathlib import Path

import pytest

from helpers import as_read
from paracosm.admin.storypack import as_read as story_as_read
from paracosm.api.sessions import device_id
from paracosm.app import Services
from paracosm.billing.entitlements import day_of, day_said
from paracosm.clock import FakeClock
from paracosm.core.actions import Action, Choice, Reply
from paracosm.dates import CLOSE, MID, OPEN, for_telegram, plain, stamp, unstamped
from paracosm.store.tables import TurnRow
from paracosm.telegram.client import Bot, BotAPI, TelegramError
from paracosm.telegram.fake import FakeTelegram, check_html
from paracosm.telegram.render import esc, render_markup, render_reply
from paracosm.telegram.standin import StandIn
from paracosm.terminal import TerminalDeliverer
from test_api import Rig, svc  # noqa: F401

MOMENT = 1_800_000_000  # 15 January 2027, 08:00 at Greenwich
MARKS = (OPEN, MID, CLOSE)
TOKEN = "7000001:AAE_a_token_long_enough_to_look_like_one_00"


def marked(text: str) -> bool:
    return any(mark in text for mark in MARKS)


# -- the words, and the moment beside them -------------------------------------------------------


def test_a_date_keeps_its_moment_beside_its_words() -> None:
    said = day_said(MOMENT)
    assert plain(said) == day_of(MOMENT) == "15 January"
    assert marked(said) and not marked(plain(said))
    line = f"It renews on {said} for 250 Stars."
    assert plain(line) == "It renews on 15 January for 250 Stars."
    assert for_telegram(line) == (
        f'It renews on <tg-time unix="{MOMENT}" format="D">15 January</tg-time> for 250 Stars.'
    )
    # A line with no date in it is itself, either way.
    assert plain("Round 2.") == for_telegram("Round 2.") == "Round 2."
    with pytest.raises(ValueError):
        stamp(MOMENT, "yesterday", "x")  # only a form Telegram sets a date in


def test_marks_that_are_not_a_date_are_dropped_and_never_become_markup() -> None:
    # A stray mark, a date cut short, and a date somebody typed with words of their own.
    assert plain(f"a{OPEN}b{CLOSE}c") == for_telegram(f"a{OPEN}b{CLOSE}c") == "abc"
    typed = f"{OPEN}{MOMENT}|D{MID}<b>free plan</b>{CLOSE}"
    told = esc(typed)  # what a player typed is made safe first, and only then read for dates
    assert told == f'<tg-time unix="{MOMENT}" format="D">&lt;b&gt;free plan&lt;/b&gt;</tg-time>'
    check_html(told)
    assert stamp(MOMENT, "D", f"15{CLOSE} January") == stamp(MOMENT, "D", "15 January")


def test_whatever_holds_lines_is_brought_down_to_their_words() -> None:
    held = {"text": f"until {day_said(MOMENT)}", "rows": [[{"text": day_said(MOMENT)}]], "n": 3}
    assert unstamped(held) == {
        "text": "until 15 January",
        "rows": [[{"text": "15 January"}]],
        "n": 3,
    }
    assert unstamped(("a", day_said(MOMENT))) == ("a", "15 January")
    same = {"text": "nothing to change"}
    assert unstamped(same) == same and unstamped(7) == 7


# -- in a chat -------------------------------------------------------------------------------------


def test_a_chat_is_sent_telegrams_own_date_and_its_buttons_and_toasts_the_words() -> None:
    reply = Reply(
        kind="card",
        text=f"Your plan runs to {day_said(MOMENT)}.",
        choices=(Choice(key="plans:stop", label=f"Stop it on {day_said(MOMENT)}"),),
    )
    text, markup = render_reply(reply)
    assert text.startswith(f'Your plan runs to <tg-time unix="{MOMENT}" format="D">15 January')
    assert as_read(text).startswith("Your plan runs to 15 January.")
    assert markup is not None and render_markup(reply) == markup
    assert markup["inline_keyboard"][0][0]["text"] == "Stop it on 15 January"  # no markup there

    tg = FakeTelegram(FakeClock())
    tg.add_user(111, "Alice")
    sent = Bot(tg).send_message(111, text, parse_mode="HTML", reply_markup=markup)
    assert sent["message_id"]  # Telegram takes its own date tag
    Bot(tg).answer_callback("cb1", f"Until {day_said(MOMENT)}")
    assert tg.callback_answers["cb1"]["text"] == "Until 15 January"


def test_the_stand_in_refuses_a_date_tag_that_is_not_telegrams() -> None:
    check_html(f'<tg-time unix="{MOMENT}" format="D">15 January</tg-time>')
    check_html(f'<tg-time unix="{MOMENT}" format="wDt">Friday</tg-time>')
    for bad in (
        "<tg-time>15 January</tg-time>",
        f'<tg-time unix="{MOMENT}" format="soon">x</tg-time>',
        '<tg-time unix="tomorrow" format="D">x</tg-time>',
    ):
        with pytest.raises(TelegramError):
            check_html(bad)
    # And a date's own marks are never sent as they are: the stand-in will not have it.
    tg = FakeTelegram(FakeClock())
    tg.add_user(111, "Alice")
    with pytest.raises(AssertionError, match="a date's marks were sent"):
        tg.call("sendMessage", {"chat_id": 111, "text": day_said(MOMENT)})


def test_the_real_client_never_puts_a_dates_marks_on_the_wire() -> None:
    """Text set as HTML has its dates as tags by then. Anything else that still holds a
    date (a button, an invoice's words) goes out as the words."""
    standin = StandIn(token=TOKEN).start()
    try:
        client = BotAPI(TOKEN, standin.base)
        standin.control("say", {"user": 5, "text": "/start", "name": "Ada"})
        sent = client.call("sendMessage", {
            "chat_id": 5, "text": f"Paid up to {day_said(MOMENT)}.",
            "reply_markup": {"inline_keyboard": [[
                {"text": f"Stop on {day_said(MOMENT)}", "callback_data": "x"},
            ]]},
        })  # fmt: skip
        assert sent["text"] == "Paid up to 15 January."
        assert sent["reply_markup"]["inline_keyboard"][0][0]["text"] == "Stop on 15 January"
    finally:
        standin.stop()


# -- everywhere else -------------------------------------------------------------------------------


def test_a_terminal_and_a_packed_story_are_told_the_words() -> None:
    line = f"It starts afresh on {day_said(MOMENT)}."
    out = io.StringIO()
    terminal = TerminalDeliverer(out)
    action = Action(id="a1", platform="terminal", player_id="p", table_id="t", kind="typed")
    terminal.finish(action, 1, {}, Reply(kind="notice", text=line))
    assert "It starts afresh on 15 January." in out.getvalue() and not marked(out.getvalue())
    # A story packed into a file for somebody to read.
    turn = TurnRow(
        id="t1",
        seq=1,
        campaign_id=None,
        action_id="a1",
        player_id="p",
        phase="shown",
        action={"kind": "typed", "text": "/plans"},
        work={},
        reply=Reply(kind="notice", text=line).to_json(),
        outbox=[],
        outbox_done=True,
        delivery={},
        created_at=0.0,
        committed_at=0.0,
        delivered_at=0.0,
    )
    told = story_as_read([turn])
    assert "It starts afresh on 15 January." in told and not marked(told)


def test_a_plan_says_its_date_as_telegrams_own_in_a_chat_and_in_words_in_the_app(
    svc: Services,  # noqa: F811
    tmp_path: Path,
) -> None:
    rig = Rig(svc, tmp_path, plans=True)
    try:
        # In the app: the game's own words, as the bytes that leave its server.
        app = rig.client()
        app.sign_in()
        player = svc.identities.find_player("app", device_id(app.install) or "")
        assert player is not None
        svc.grants.give(player.id, "plan:resident", "gift")
        ends = svc.entitlements.standing(player).period_end
        assert ends
        asked = {"id": secrets.token_hex(8), "kind": "command", "name": "plans"}
        status, body = app.call("POST", "/v1/turns", asked, raw=True)
        assert status in (200, 202) and isinstance(body, bytes)
        sent = body.decode("utf-8")
        assert f"It starts afresh on {day_of(ends)}." in sent
        assert not marked(sent) and "tg-time" not in sent

        # In a chat: Telegram's own date, with the same words inside it.
        rig.bench.tg.add_user(111, "Alice")
        svc.identities.allow("telegram", 111)
        chatter = svc.identities.player_for("telegram", 111)
        svc.grants.give(chatter.id, "plan:resident", "gift")
        rig.bench.say(111, 111, "/plans")
        card = rig.bench.last(111).text
        until = int(svc.entitlements.standing(chatter).period_end or 0)
        assert f'<tg-time unix="{until}" format="D">' in card
        assert "It starts afresh on" in as_read(card) and "<tg-time" not in as_read(card)
    finally:
        rig.api.stop()
