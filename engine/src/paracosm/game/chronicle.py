"""A story written down: what happened, turn by turn, how it ended, and every roll.

This is the plain chronicle. It is put together by code from the story's own journal and
roll log, costs nothing, and is the player's to take away. The illustrated chronicle is
built on top of it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from paracosm.game.models import CampaignState
from paracosm.game.pacing import chapter_count
from paracosm.game.spine import Spine
from paracosm.game.verbs import rolls_reply
from paracosm.strings import Catalogue

RULE = "─" * 40


def story_lines(journal: Sequence[dict[str, Any]]) -> list[str]:
    """The journal as numbered lines, one for each turn that was played."""
    lines = []
    for entry in journal:
        turn = int(entry.get("turn") or 0)
        summary = " ".join(str(entry.get("summary") or "").split())
        if turn < 1 or not summary:
            continue
        lines.append(f"{turn:>3}. {summary}")
    return lines


def ending_title(state: CampaignState, spine: Spine | None) -> str:
    if not state.ended or spine is None:
        return ""
    return next((e.title for e in spine.endings if e.id == state.ending_id), "")


def chronicle_text(
    state: CampaignState,
    spine: Spine | None,
    journal: Sequence[dict[str, Any]],
    rolls: Sequence[dict[str, Any]],
    strings: Catalogue,
    *,
    when: float,
) -> str:
    """The whole chronicle as plain text."""
    t = strings.t
    day = datetime.fromtimestamp(when, tz=UTC).strftime("%d %B %Y").lstrip("0")
    out = [state.title.upper(), t("chronicle.told", day=day, turns=state.turn), ""]
    out.append(t("quests.goal", goal=state.goal))
    if state.stakes:
        out.append(t("quests.stakes", stakes=state.stakes))
    heroes = [seat for seat in state.seats if seat.player_id or not state.party]
    for hero in heroes:
        who = f"{hero.name}, {hero.concept}" if hero.concept else hero.name
        out.append(t("chronicle.hero", who=who))
    out.extend(["", RULE, t("chronicle.how_it_went"), ""])
    told = story_lines(journal)
    out.extend(told or [t("chronicle.nothing_yet")])
    out.extend(["", RULE])
    if state.ended:
        title = ending_title(state, spine) or t("ending.title")
        out.extend([t("chronicle.ended", title=title), ""])
        if state.scene.last_narration:
            out.extend([state.scene.last_narration, ""])
    else:
        out.extend(
            [
                t("chronicle.unfinished", chapter=state.chapter + 1, of=chapter_count(state)),
                "",
            ]
        )
        if state.scene.last_narration:
            out.extend([state.scene.last_narration, ""])
    carried = [(seat.name, seat.inventory) for seat in heroes if seat.inventory]
    for name, items in carried:
        out.append(t("chronicle.carried", name=name, items=", ".join(items)))
    if rolls:
        out.extend(["", RULE, rolls_reply(rolls, strings, limit=len(rolls)).text])
    out.extend(["", RULE, t("chronicle.footer")])
    return "\n".join(out) + "\n"


def file_name(title: str) -> str:
    """A safe name for the file: letters, digits and dashes from the title."""
    words = "".join(ch.lower() if ch.isascii() and ch.isalnum() else " " for ch in title).split()
    return ("-".join(words)[:60].strip("-") or "story") + ".txt"
