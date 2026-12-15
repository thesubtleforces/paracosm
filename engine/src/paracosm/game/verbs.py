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
from paracosm.game.mechanics import chance, choice_chance, needed, rolled_words, verdict
from paracosm.game.models import (
    DIFFICULTY_LABEL,
    RATINGS,
    STATS,
    CampaignState,
    Character,
    PendingChoice,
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


def scene_choices(state: CampaignState, strings: Catalogue) -> tuple[Choice, ...]:
    """The committed choices under a scene, each with what a player should know before
    tapping it: the chance that it works and what it risks.

    A risky choice used to look like any other, and its odds were a surprise. The chance
    is the hero's own, so it is given where there is one hero. At a table every hero's
    differs and a button is shared: each player is told theirs when they move. A player
    who has asked for the dice to be hidden is shown neither number nor risk.
    """
    shown = state.settings.dice_shown
    hero = state.seats[0] if len(state.seats) == 1 and shown else None
    return tuple(
        Choice(
            key=choice.key,
            label=choice.label,
            emoji=choice.emoji,
            kind=choice.kind,
            chance=None if hero is None else choice_chance(state, hero, choice),
            risk=strings.t(f"risk.{choice.risk}") if shown and _at_risk(choice) else "",
        )
        for choice in state.pending
    )


def _at_risk(choice: PendingChoice) -> bool:
    """Whether a choice can cost anything: one that is not rolled for cannot fail."""
    return choice.stat is not None and choice.risk != "none"


def risk_line(choices: Sequence[Choice], strings: Catalogue) -> str:
    """What the choices under a scene risk, in one line: "At risk: 2 harm · 3 time".

    It stands above the buttons in a chat, where a button is one short line and a long
    one is cut off. Empty for a scene in which nothing is at stake.
    """
    risks = [f"{choice.key} {choice.risk}" for choice in choices if choice.risk]
    return strings.t("risk.line", risks=" · ".join(risks)) if risks else ""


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
    choices = scene_choices(state, strings) if kind == "scene" else ()
    return Reply(
        kind=kind,
        text=text,
        dice_line=dice,
        status_line=status_line(state),
        choices=choices,
        free_text_hint=strings.t("scene.free_text") if choices else "",
        hint=hint,
        extra={
            "choice_seq": state.pending_seq,
            "risk_line": risk_line(choices, strings),
            **(extra or {}),
        },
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
    """The fairness log: for each roll, what was committed first and what the die said.

    The same plain words as the line above a scene, and then everything that line leaves
    out, for anyone who wants to check a roll: the difficulty by name, who set it and
    when, every die, the skill's bonus and the sum.
    """
    if not records:
        return Reply(kind="notice", text=strings.t("rolls.empty"))
    lines = [strings.t("rolls.title")]
    for record in list(records)[-limit:]:
        dice = [int(d) for d in record.get("dice") or []]
        kept = int(record.get("kept", 0))
        modifier = int(record.get("modifier", 0))
        dc = int(record.get("dc", 0))
        mode = str(record.get("mode") or "normal")
        difficulty = str(record.get("difficulty") or "")
        stat = str(record.get("stat") or "").capitalize()
        what = (
            strings.t("rolls.attack", stat=stat) if difficulty == "attack"
            else strings.t(
                "rolls.test", difficulty=DIFFICULTY_LABEL.get(difficulty, difficulty), stat=stat
            )
        )  # fmt: skip
        by = "rolls.by_referee" if record.get("committed_by") == "referee" else "rolls.by_choice"
        outcome = str(record.get("outcome"))
        lines.append(
            strings.t(
                "rolls.line",
                turn=record.get("story_turn") or record.get("turn"),
                who=record.get("who", ""),
                what=what,
                by=strings.t(by),
                chance=chance(modifier, dc, mode),
                rolled=rolled_words(dice, kept, mode),
                needed=needed(modifier, dc),
                # A roll logged before near misses were told apart has no note of its
                # cost; it was a plain success or a plain failure, and reads as one.
                outcome=verdict(outcome, bool(record.get("cost", True))),
                kept=kept,
                sign="+" if modifier >= 0 else "−",
                modifier=abs(modifier),
                total=record.get("total"),
                dc=dc,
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
        choices=(choices := scene_choices(state, strings)),
        free_text_hint=strings.t("scene.free_text"),
        extra={"choice_seq": state.pending_seq, "risk_line": risk_line(choices, strings)},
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
