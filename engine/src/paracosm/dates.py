"""A date said to a player, with the moment it stands for kept beside the words.

The game says a date in its own words and one clock: "14 January", by the clock at
Greenwich. Telegram can show a date in each reader's own time zone and language (a
"date_time" entity, Bot API 9.5). So a line that says a date carries the moment with it,
between three marks no keyboard types. Telegram's renderer turns that into Telegram's own
date, with the game's words as what an older app shows. Everything else that reads the line
(the app, a terminal, a file, a button's label) takes the words and drops the marks.
"""

from __future__ import annotations

import re
from typing import Any

OPEN, MID, CLOSE = "\ue000", "\ue001", "\ue002"
# How Telegram is to set it: r (how long from now), or w (weekday), d or D (the date, short
# or long) and t or T (the time, short or long), in that order.
FORM = r"r|w?[dD]?[tT]?"
_STAMP = re.compile(f"{OPEN}(\\d{{1,12}})\\|({FORM}){MID}([^{OPEN}{MID}{CLOSE}]*){CLOSE}")
_MARKS = re.compile(f"[{OPEN}{MID}{CLOSE}]")


def stamp(moment: float, form: str, words: str) -> str:
    """``words``, carrying the moment they stand for and how Telegram is to set it."""
    if not re.fullmatch(FORM, form):
        raise ValueError(f"not a form Telegram sets a date in: {form!r}")
    return f"{OPEN}{int(moment)}|{form}{MID}{_MARKS.sub('', words)}{CLOSE}"


def plain(text: str) -> str:
    """The words alone: what every reader but Telegram's own date is given."""
    return _MARKS.sub("", _STAMP.sub(lambda found: found.group(3), text))


def for_telegram(escaped: str) -> str:
    """Text already made safe for Telegram's HTML, with each date in it as Telegram's own."""
    made = _STAMP.sub(
        lambda found: (
            f'<tg-time unix="{found.group(1)}" format="{found.group(2)}">{found.group(3)}</tg-time>'
        ),
        escaped,
    )
    return _MARKS.sub("", made)


def unstamped(value: Any) -> Any:
    """Anything bound for somewhere that cannot show Telegram's date, with every line in
    it brought down to its words. What is not text, or a holder of text, is left as it is."""
    if isinstance(value, str):
        return plain(value) if _MARKS.search(value) else value
    if isinstance(value, dict):
        return {key: unstamped(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(unstamped(item) for item in value)
    return value
