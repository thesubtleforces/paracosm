"""Turn a reply into a Telegram message. Everything a model or a player wrote is escaped
here; no other module builds message markup."""

from __future__ import annotations

import html
from typing import Any

from paracosm import RULES_VERSION
from paracosm.core.actions import Choice, Reply, make_callback
from paracosm.dates import for_telegram, plain
from paracosm.game.text import first_namings
from paracosm.telegram.client import button, inline_keyboard, url_button

MAX_BUTTON_TEXT = 64
DECIDES = "primary"  # how Telegram is asked to colour a deciding choice's button
# The two small buttons under a table's scene share one row and belong to that scene.
TOOL_KEYS = ("t:say", "t:x")


def esc(text: str) -> str:
    """Text made safe for Telegram's HTML. A date that carries its moment becomes
    Telegram's own date, shown to each reader by their own clock (``paracosm.dates``)."""
    return for_telegram(html.escape(str(text), quote=False))


def told(reply: Reply) -> str:
    """A scene's words, escaped, with the name of each person it introduces in bold where
    it is first said: a reader sees someone new arrive. Its paragraphs are kept."""
    text = esc(reply.text)
    met = reply.extra.get("met")
    names = [esc(m["name"]) for m in met if isinstance(m, dict) and m.get("name")] if met else []
    for start, end in reversed(first_namings(text, names)):
        text = f"{text[:start]}<b>{text[start:end]}</b>{text[end:]}"
    return text


# A roll's bar: the die's twenty faces in a row, in characters every phone has. A pale
# one is a face that fails, a middle one a face that works at a cost, a dark one a face
# that works, and the solid one is where the die fell. It is the app's bar of a roll
# (app/src/components/roll-bar.tsx), for a chat, where Telegram takes no drawing from a
# bot for now (telegram/widgets.py).
BAR_FAILS, BAR_CLOSE, BAR_CLEAN, BAR_LANDED = "░", "▒", "▓", "█"


def roll_bar(roll: Any) -> str:
    """A roll as a bar of twenty characters, from its numbers. Nothing, for anything that
    is not a roll's numbers: a bar is drawn from what was rolled or not at all."""
    try:
        needed, works_from, rolled = (int(roll[key]) for key in ("needed", "works_from", "rolled"))
    except (KeyError, TypeError, ValueError):
        return ""
    if not 1 <= rolled <= 20:
        return ""

    def cell(face: int) -> str:
        if face == rolled:
            return BAR_LANDED
        if face >= needed:
            return BAR_CLEAN
        return BAR_CLOSE if face >= works_from else BAR_FAILS

    return "".join(cell(face) for face in range(1, 21))


def render_text(reply: Reply, bar: bool = False) -> str:
    """A reply as a chat's message. ``bar`` puts a roll's bar under its line of words."""
    parts: list[str] = []
    extra = reply.extra
    if reply.kind in ("scene", "ending"):
        if reply.dice_line:
            drawn = roll_bar(extra.get("roll")) if bar else ""
            parts.append(f"<i>{esc(reply.dice_line)}</i>" + (f"\n{drawn}" if drawn else ""))
        closes = reply.kind == "ending" and bool(extra.get("mark"))
        if reply.kind == "ending" and extra.get("title") and not closes:
            parts.append(f"<b>{esc(extra['title'])}</b>")  # an ending written by an older version
        if extra.get("premise"):
            # A story built for its player opens under its name, with what they need to
            # know before its first scene.
            name = f"<b>{esc(extra['title'])}</b>\n" if extra.get("title") else ""
            parts.append(f"{name}{esc(extra['premise'])}")
        scene = f"<blockquote>{told(reply)}</blockquote>"
        if reply.kind == "scene" and extra.get("place"):
            # Where the story has come to, over the scene that is there. It stands on
            # the scene with no line between, as a heading does.
            scene = f"<b>📍 {esc(extra['place'])}</b>\n{scene}"
        parts.append(scene)
        if closes:
            # The end, said outright and after the telling, with which ending this was:
            # a name in bold above a last scene read as one more chapter's heading.
            mark = f"<b>{esc(extra['mark'])}</b>"
            parts.append(f"{mark}\n{esc(extra['yours'])}" if extra.get("yours") else mark)
        if extra.get("hero_line"):
            parts.append(esc(extra["hero_line"]))
        if extra.get("goal_line"):
            parts.append(f"<b>{esc(extra['goal_line'])}</b>")
        if reply.kind == "scene":
            parts.append(_standing(reply))
        if reply.kind == "ending" and extra.get("stats"):
            parts.append(esc(extra["stats"]))
        if reply.kind == "scene" and extra.get("round_line"):
            parts.append(esc(extra["round_line"]))
    elif reply.kind == "sheet":
        parts.append(f"<pre>{esc(reply.text)}</pre>")
    else:
        parts.append(esc(reply.text))
        if reply.choices:
            parts.append(_standing(reply))
    if reply.hint:
        parts.append(f"<i>{esc(reply.hint)}</i>")
    parts.append(_choices(reply))  # last but for the line that goes on from them
    if reply.free_text_hint:
        parts.append(esc(reply.free_text_hint))
    return "\n\n".join(p for p in parts if p.strip())


# Where a rich scene's picture stands, and the name it is handed over under.
PICTURE = "scene"
PICTURE_BLOCK = f'<figure><img src="tg://photo?id={PICTURE}"/></figure>'


def render_rich(reply: Reply, bar: bool = False) -> str:
    """A scene or an ending as a rich message (Bot API 10.1): the place as a heading, the
    telling in paragraphs, the choices under it, and where the story stands as the
    message's footer. The same words as ``render_text``; how they are set differs. A
    picture, when there is one, is put over all of it (``PICTURE_BLOCK``)."""
    extra, parts = reply.extra, []
    if reply.dice_line:
        parts.append(f"<p><i>{esc(reply.dice_line)}</i></p>")
        drawn = roll_bar(extra.get("roll")) if bar else ""
        if drawn:
            parts.append(f"<p>{drawn}</p>")
    closes = reply.kind == "ending" and bool(extra.get("mark"))
    if extra.get("premise"):
        if extra.get("title"):
            parts.append(f"<h2>{esc(extra['title'])}</h2>")
        parts.append(f"<p>{esc(extra['premise'])}</p>")
    elif reply.kind == "ending" and extra.get("title") and not closes:
        parts.append(f"<p><b>{esc(extra['title'])}</b></p>")
    if reply.kind == "scene" and extra.get("place"):
        parts.append(f"<h3>📍 {esc(extra['place'])}</h3>")
    for paragraph in told(reply).split("\n\n"):
        if paragraph.strip():
            parts.append("<p>" + paragraph.strip().replace("\n", "<br>") + "</p>")
    if closes:
        mark = f"<b>{esc(extra['mark'])}</b>"
        parts.append(
            f"<p>{mark}<br>{esc(extra['yours'])}</p>" if extra.get("yours") else f"<p>{mark}</p>"
        )
    if extra.get("hero_line"):
        parts.append(f"<p>{esc(extra['hero_line'])}</p>")
    if extra.get("goal_line"):
        parts.append(f"<p><b>{esc(extra['goal_line'])}</b></p>")
    if reply.kind == "ending" and extra.get("stats"):
        parts.append(f"<p>{esc(extra['stats'])}</p>")
    if reply.hint:
        parts.append(f"<p><i>{esc(reply.hint)}</i></p>")
    if choices := _choices(reply):
        parts.append("<p>" + choices.replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>")
    if reply.free_text_hint:
        parts.append(f"<p>{esc(reply.free_text_hint)}</p>")
    if reply.kind == "scene" and reply.status_line:
        parts.append(f"<footer>{esc(reply.status_line)}</footer>")
    return "".join(parts)


def _standing(reply: Reply) -> str:
    """Where the story stands."""
    return f"<i>{esc(reply.status_line)}</i>" if reply.status_line else ""


def _offered(reply: Reply) -> list[Choice]:
    """The choices a scene puts, as against the other buttons a message can carry."""
    return [choice for choice in reply.choices if choice.key.isdigit() and not choice.url]


def _mark(choice: Choice) -> str:
    """What a choice goes by on its button, and where it is written out: 2 🧠."""
    return f"{choice.key} {choice.emoji}".strip()


def _choices(reply: Reply) -> str:
    """A scene's choices written out whole, each with the chance that it works, and under
    them what they risk. They are said here and not on their buttons: a button is one
    line, and a phone cuts it at about forty characters. One choice in three lost its
    last words there, or its chance. In the message they wrap, whatever size of text the
    reader has set. They come last in it, over the buttons that stand for them."""
    lines = []
    for choice in _offered(reply):
        odds = "" if choice.chance is None else f" · {choice.chance}%"
        lines.append(f"<b>{esc(_mark(choice))}</b> {esc(choice.label)}{odds}")
    risks = reply.extra.get("risk_line") if lines else ""
    return "\n".join(lines) + (f"\n\n{esc(risks)}" if risks else "")


def render_markup(reply: Reply) -> dict[str, Any] | None:
    if not reply.choices:
        return None
    seq = int(reply.extra.get("choice_seq") or 0)
    rows: list[list[dict[str, Any]]] = []
    if offered := _offered(reply):
        # One row of short buttons, in the order the choices are written out above it. A
        # story's deciding choices are the only coloured buttons there are. The colour is
        # the app's own accent and never green or red: a decision is not right or wrong.
        rows.append(
            [
                button(
                    _mark(choice),
                    make_callback(RULES_VERSION, seq, choice.key),
                    style=DECIDES if choice.decides else "",
                )
                for choice in offered
            ]
        )
    rating: list[dict[str, Any]] = []
    tools: list[dict[str, Any]] = []
    for choice in reply.choices:
        if choice in offered:
            continue
        if choice.url:
            rows.append([url_button(f"{choice.emoji} {choice.label}".strip(), choice.url)])
            continue
        if choice.key.startswith("rate:"):
            # The three ratings share one row of small buttons under the ending.
            data = make_callback(RULES_VERSION, 0, choice.key)
            rating.append(button(choice.emoji or choice.label, data))
            continue
        if choice.key in TOOL_KEYS:
            data = make_callback(RULES_VERSION, seq, choice.key)
            tools.append(button(f"{choice.emoji} {choice.label}".strip(), data))
            continue
        text = plain(f"{choice.emoji} {choice.label}".strip())  # a button holds no markup
        if len(text) > MAX_BUTTON_TEXT:
            text = text[: MAX_BUTTON_TEXT - 1].rstrip() + "…"
        rows.append([button(text, make_callback(RULES_VERSION, 0, choice.key))])
    if tools:
        rows.append(tools)
    if rating:
        rows.append(rating)
    return inline_keyboard(rows)


def render_reply(reply: Reply, bar: bool = False) -> tuple[str, dict[str, Any] | None]:
    return render_text(reply, bar), render_markup(reply)
