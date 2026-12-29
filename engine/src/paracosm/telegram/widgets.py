"""Widgets: small drawings a message can hold (Bot API 10.4).

A widget is one page of HTML that the Telegram app itself runs, with no network at all.
Its code is fixed when it is sent; what it shows comes from a short piece of state sent
with it. Telegram takes at most 32,768 bytes of HTML, and 4,096 once its server has
compressed them, and Python's zlib counts exactly as that server does. In the autumn of
2026 a widget can be sent only to a private chat, and cannot be forwarded.

**Since 13 November 2026 Telegram takes a widget from no ordinary bot at all**, in a
private chat or anywhere. It answers ``INPUT_MEDIA_WIDGET_NOT_ALLOWED``. Its own pages
still say a private chat works and do not list that answer. The people who keep its Bot
API say so in their own tracker (tdlib/telegram-bot-api, issue 947): there is no date for
their return, and nothing a bot can apply for. The game's maker met it on 29 December,
the first time a drawn roll was sent to a real chat. So the drawn roll stays switched
off, and where it is switched on a roll is said in words, as it is wherever Telegram
will not take a drawing.

The one widget here is the roll: the die's twenty faces in a row as the app draws them,
the face it landed on standing tall, and the arch lit when the roll works. It carries no
words. The words are the caption under it, which is also all that an older Telegram app
shows, and what a notification reads.
"""

from __future__ import annotations

import json
import zlib
from collections.abc import Mapping
from functools import cache
from typing import Any

from paracosm.paths import WIDGETS_DIR

MAX_HTML, MAX_PACKED, MAX_STATE = 32_768, 4_096, 1_024
# Telegram's answer while it takes widgets from no ordinary bot (see above).
SWITCHED_OFF = "INPUT_MEDIA_WIDGET_NOT_ALLOWED"
ROLL_HEIGHT = 70  # its height in a chat, told to the app before the widget has loaded
# Three rolls for the maker to look at on a real phone: one that works, one that is close
# and one that fails, each with the line of words a real one would have under it.
SAMPLE_ROLLS: tuple[tuple[dict[str, Any], str], ...] = (
    ({"needed": 9, "works_from": 6, "rolled": 16, "works": True},
     "🎲 Read the scratches on the brass: needed 9, rolled 16. It works."),
    ({"needed": 12, "works_from": 9, "rolled": 10, "works": True},
     "🎲 Call down to the keeper: needed 12, rolled 10. Close: it works, at a cost."),
    ({"needed": 15, "works_from": 12, "rolled": 3, "works": False},
     "🎲 Climb out onto the catwalk: needed 15, rolled 3. It fails."),
)  # fmt: skip


def packed_size(html: str) -> int:
    """How large Telegram's server will find a widget once it has compressed it."""
    return len(zlib.compress(html.encode("utf-8"), 9))


@cache
def roll_html() -> str:
    return (WIDGETS_DIR / "roll.html").read_text(encoding="utf-8")


def roll_state(roll: Mapping[str, Any]) -> str:
    """What the roll's drawing is told: the lowest face that works cleanly, the lowest that
    works at all, the face the die showed, and whether it worked."""
    state = {
        "n": int(roll["needed"]),
        "f": int(roll["works_from"]),
        "r": int(roll["rolled"]),
        "k": 1 if roll["works"] else 0,
    }
    return json.dumps(state, separators=(",", ":"))


def roll_message(roll: Mapping[str, Any], caption_html: str) -> dict[str, Any]:
    """What sendWidget is given for one roll, bar the chat it goes to."""
    return {
        "html": roll_html(),
        "chat_data": roll_state(roll),
        "height": ROLL_HEIGHT,
        "caption": caption_html,
        "parse_mode": "HTML",
        "disable_notification": True,  # the scene that follows is what a phone should say
    }
