"""Replies that code writes without asking a model.

The sheet, the inventory, the quest log, the recap, the roll log, the help text, a fresh
look at the current scene, the out-of-character settings and the Fourth Wall are all
rendered from state. They cost nothing, they cannot drift, and they answer at once.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from paracosm.core.actions import Choice, Reply
from paracosm.game.mechanics import OUTCOME_WORDS
from paracosm.game.models import (
    DIFFICULTY_LABEL,
    RATINGS,
    STATS,
    CampaignState,
    Character,
)
from paracosm.game.pacing import chapter_count, clock_text, objective_text, status_line
from paracosm.strings import Catalogue

# Words a player may type instead of a slash command. Everything else is an action.
CODE_VERBS: dict[str, str] = {
    "look": "look", "l": "look",
    "inventory": "inventory", "inv": "inventory", "i": "inventory",
    "sheet": "sheet", "stats": "sheet",
    "quests": "quests", "quest": "quests", "journal": "quests",
    "recap": "recap", "story": "recap",
    "rolls": "rolls",
    "help": "help", "?": "help",
    "xyzzy": "xyzzy",
}  # fmt: skip

PICTURE_LEVELS = ("off", "fewer", "normal", "more")
_OOC_RE = re.compile(r"^\s*ooc\s*[:\-]\s*(.*)$", re.IGNORECASE | re.DOTALL)


def scene_choices(state: CampaignState) -> tuple[Choice, ...]:
    return tuple(Choice(key=c.key, label=c.label, emoji=c.emoji) for c in state.pending)


def scene_reply(
    state: CampaignState,
    strings: Catalogue,
    text: str,
    *,
    dice: str = "",
    hint: str = "",
    kind: str = "scene",
    extra: dict[str, Any] | None = None,
) -> Reply:
    """A scene with the status line and the committed choices under it."""
    choices = scene_choices(state) if kind == "scene" else ()
    return Reply(
        kind=kind,
        text=text,
        dice_line=dice,
        status_line=status_line(state),
        choices=choices,
        free_text_hint=strings.t("scene.free_text") if choices else "",
        hint=hint,
        extra={"choice_seq": state.pending_seq, **(extra or {})},
    )


def look_reply(state: CampaignState, strings: Catalogue, lead: str = "") -> Reply:
    """The current scene again, with fresh eyes. No time passes."""
    text = state.scene.last_narration or state.scene.summary or strings.t("recap.empty")
    return scene_reply(state, strings, text, hint=lead)


def sheet_reply(character: Character, strings: Catalogue) -> Reply:
    if character.concept:
        title = strings.t("sheet.title", name=character.name, concept=character.concept)
    else:
        title = strings.t("sheet.title_plain", name=character.name)
    lines = [title, strings.t("sheet.hp", hp=character.hp, hp_max=character.hp_max)]
    if character.conditions:
        lines.append(strings.t("sheet.conditions", conditions=", ".join(character.conditions)))
    lines.append(" · ".join(f"{s.capitalize()} {character.modifier(s):+d}" for s in STATS))
    lines.append(inventory_line(character, strings))
    return Reply(kind="sheet", text="\n".join(lines))


def inventory_line(character: Character, strings: Catalogue) -> str:
    if not character.inventory:
        return strings.t("sheet.carries_nothing")
    return strings.t("sheet.carries", items=", ".join(character.inventory))


def inventory_reply(character: Character, strings: Catalogue) -> Reply:
    return Reply(kind="sheet", text=inventory_line(character, strings))


def quests_reply(state: CampaignState, strings: Catalogue) -> Reply:
    lines = [strings.t("quests.goal", goal=state.goal)]
    if state.stakes:
        lines.append(strings.t("quests.stakes", stakes=state.stakes))
    chapter = state.current_chapter()
    if chapter is not None:
        lines.append(
            strings.t(
                "quests.chapter",
                n=state.chapter + 1,
                total=chapter_count(state),
                title=chapter.title,
            )
        )
        lines.extend(f"• {objective_text(o)}" for o in chapter.objectives)
    if state.clock is not None:
        lines.append(strings.t("quests.clock", clock=clock_text(state)))
    return Reply(kind="sheet", text="\n".join(lines))


def recap_reply(state: CampaignState, strings: Catalogue) -> Reply:
    if not state.recap.strip():
        return Reply(kind="notice", text=strings.t("recap.empty"))
    return Reply(kind="notice", text=strings.t("recap.title") + "\n" + state.recap)


def help_reply(strings: Catalogue) -> Reply:
    return Reply(kind="notice", text=strings.t("help.text"))


def rolls_reply(records: Sequence[dict[str, Any]], strings: Catalogue, limit: int = 12) -> Reply:
    """The fairness log: for each roll, what was committed first and what the die said."""
    if not records:
        return Reply(kind="notice", text=strings.t("rolls.empty"))
    lines = [strings.t("rolls.title")]
    for record in list(records)[-limit:]:
        dice = record.get("dice") or []
        die = f"d20({', '.join(str(d) for d in dice)} → {record['kept']})" if len(dice) > 1 else (
            f"d20({record['kept']})"
        )  # fmt: skip
        modifier = int(record.get("modifier", 0))
        difficulty = str(record.get("difficulty") or "")
        against = (
            f"Defense {record['dc']}" if difficulty == "attack"
            else f"{DIFFICULTY_LABEL.get(difficulty, 'DC')} {record['dc']}"
        )  # fmt: skip
        by = "rolls.by_referee" if record.get("committed_by") == "referee" else "rolls.by_choice"
        lines.append(
            strings.t(
                "rolls.line",
                turn=record.get("story_turn") or record.get("turn"),
                who=record.get("who", ""),
                stat=str(record.get("stat") or "").capitalize(),
                against=against,
                by=strings.t(by),
                dice=die,
                sign="+" if modifier >= 0 else "−",
                modifier=abs(modifier),
                total=record.get("total"),
                outcome=OUTCOME_WORDS.get(str(record.get("outcome")), str(record.get("outcome"))),
            )
        )
    return Reply(kind="sheet", text="\n".join(lines))


def xyzzy_reply(state: CampaignState, strings: Catalogue) -> Reply:
    """Something small and strange, never the same twice in a row. Changes nothing else."""
    count = state.notes.get("xyzzy", 0)
    state.notes["xyzzy"] = count + 1
    return Reply(kind="notice", text=strings.variant("xyzzy.lines", count))


def fourth_wall_reply(state: CampaignState | None, strings: Catalogue, attempts: int) -> Reply:
    """An out-of-scope request: never performed, answered in voice, signposted plainly."""
    flavor = strings.variant(
        "fourthwall.flavor", min(attempts, strings.count("fourthwall.flavor") - 1)
    )
    text = flavor + "\n\n" + strings.t("fourthwall.signpost")
    if state is None or state.ended or not state.pending:
        return Reply(kind="notice", text=text)
    return Reply(
        kind="notice",
        text=text,
        status_line=status_line(state),
        choices=scene_choices(state),
        free_text_hint=strings.t("scene.free_text"),
        extra={"choice_seq": state.pending_seq},
    )


def is_ooc(text: str) -> str | None:
    """The message after ``ooc:``, or None when the line is in character."""
    match = _OOC_RE.match(text)
    return match.group(1).strip() if match else None


def ooc_reply(
    state: CampaignState, message: str, strings: Catalogue, *, max_rating: str = "R"
) -> tuple[Reply, bool]:
    """Handle an out-of-character settings request. Returns the reply and whether state changed."""
    text = message.lower()
    if "dice" in text or "roll" in text:
        if "hide" in text or "hidden" in text:
            state.settings.dice_shown = False
            return Reply(kind="notice", text=strings.t("ooc.dice_hidden")), True
        if "show" in text:
            state.settings.dice_shown = True
            return Reply(kind="notice", text=strings.t("ooc.dice_shown")), True
    if "picture" in text or "image" in text or "art" in text.split():
        level = None
        if any(word in text for word in ("no ", "off", "stop", "none")):
            level = "off"
        elif "fewer" in text or "less" in text:
            level = "fewer"
        elif "more" in text:
            level = "more"
        elif "normal" in text or "default" in text:
            level = "normal"
        if level is not None:
            state.settings.pictures = level
            return Reply(kind="notice", text=strings.t("ooc.pictures_set", level=level)), True
    if "voice" in text or "read aloud" in text or "read it" in text:
        if any(word in text for word in ("no ", "off", "stop", "none", "quiet")):
            state.settings.voice = "off"
            return Reply(kind="notice", text=strings.t("ooc.voice_off")), True
        state.settings.voice = "on"
        return Reply(kind="notice", text=strings.t("ooc.voice_on")), True
    if "rating" in text or "rated" in text:
        wanted = None
        for rating in sorted(RATINGS, key=len, reverse=True):
            if re.search(rf"(?<![a-z0-9-]){re.escape(rating.lower())}(?![a-z0-9-])", text):
                wanted = rating
                break
        if wanted is not None:
            if RATINGS.index(wanted) > RATINGS.index(max_rating):
                wanted = max_rating
            state.settings.rating = wanted
            return Reply(kind="notice", text=strings.t("ooc.rating_set", rating=wanted)), True
    return Reply(kind="notice", text=strings.t("ooc.help")), False
