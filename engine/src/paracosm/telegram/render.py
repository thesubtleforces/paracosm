"""Turn a reply into a Telegram message. Everything a model or a player wrote is escaped
here; no other module builds message markup."""

from __future__ import annotations

import html
from typing import Any

from paracosm import RULES_VERSION
from paracosm.core.actions import Reply, make_callback
from paracosm.telegram.client import button, inline_keyboard, url_button

MAX_BUTTON_TEXT = 64
# The two small buttons under a table's scene share one row and belong to that scene.
TOOL_KEYS = ("t:say", "t:x")


def esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def render_text(reply: Reply) -> str:
    parts: list[str] = []
    extra = reply.extra
    if reply.kind in ("scene", "ending"):
        if reply.dice_line:
            parts.append(f"<i>{esc(reply.dice_line)}</i>")
        if reply.kind == "ending" and extra.get("title"):
            parts.append(f"<b>{esc(extra['title'])}</b>")
        parts.append(f"<blockquote>{esc(reply.text)}</blockquote>")
        if extra.get("hero_line"):
            parts.append(esc(extra["hero_line"]))
        if extra.get("goal_line"):
            parts.append(f"<b>{esc(extra['goal_line'])}</b>")
        if reply.status_line and reply.kind == "scene":
            parts.append(f"<i>{esc(reply.status_line)}</i>")
        if reply.kind == "ending" and extra.get("stats"):
            parts.append(esc(extra["stats"]))
        if reply.kind == "scene" and extra.get("round_line"):
            parts.append(esc(extra["round_line"]))
    elif reply.kind == "sheet":
        parts.append(f"<pre>{esc(reply.text)}</pre>")
    else:
        parts.append(esc(reply.text))
        if reply.status_line and reply.choices:
            parts.append(f"<i>{esc(reply.status_line)}</i>")
    if reply.hint:
        parts.append(f"<i>{esc(reply.hint)}</i>")
    if reply.free_text_hint:
        parts.append(esc(reply.free_text_hint))
    return "\n\n".join(p for p in parts if p.strip())


def render_markup(reply: Reply) -> dict[str, Any] | None:
    if not reply.choices:
        return None
    seq = int(reply.extra.get("choice_seq") or 0)
    rows = []
    rating: list[dict[str, Any]] = []
    tools: list[dict[str, Any]] = []
    for choice in reply.choices:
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
        scene_choice = choice.key.isdigit()
        label = f"{choice.emoji} {choice.label}".strip()
        text = f"{choice.key}  {label}" if scene_choice else label
        if len(text) > MAX_BUTTON_TEXT:
            text = text[: MAX_BUTTON_TEXT - 1].rstrip() + "…"
        data = make_callback(RULES_VERSION, seq if scene_choice else 0, choice.key)
        rows.append([button(text, data)])
    if tools:
        rows.append(tools)
    if rating:
        rows.append(rating)
    return inline_keyboard(rows)


def render_reply(reply: Reply) -> tuple[str, dict[str, Any] | None]:
    return render_text(reply), render_markup(reply)
