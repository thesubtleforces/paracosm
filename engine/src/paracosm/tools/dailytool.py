"""Writing a chapter of the Daily for the maker to read before anyone plays it.

A chapter is made the way a player's own world is made: one call for the opening, one for
the plan. It is kept as a draft. Nothing reaches a player until the maker has read it and
approved it, and a draft that leans on someone else's property is refused before that.
"""

from __future__ import annotations

import secrets
from dataclasses import replace

from paracosm.community.daily import Entry
from paracosm.core.engine import Engine
from paracosm.core.stories import BuildFailed, BuildRefused
from paracosm.game.models import Character
from paracosm.game.planner import PlanInvalid
from paracosm.game.spine import Spine
from paracosm.llm.base import LLMError
from paracosm.safety.classifier import classify

FORM = "daily"
RATING = "PG-13"  # the Daily is for everyone who plays here


class DraftRefused(Exception):
    """This chapter cannot be made, and the words say why."""


def check(spine: Spine) -> str:
    """Why a plan cannot be a daily chapter, or an empty string if it can."""
    if len(spine.chapters) != 1:
        return f"a daily is one chapter, and this plan has {len(spine.chapters)}"
    if len(spine.endings) < 2:
        return "a daily needs at least two endings, or there is nothing to compare"
    return ""


def draft(
    engine: Engine, serial: str, premise: str, *, tier: str = "top", line: str = "starter_content"
) -> Entry:
    """Write the next chapter of a serial from a premise, and keep it as a draft."""
    svc = engine.svc
    premise = " ".join(premise.split())
    if classify(premise, "world_prompt") is not None:
        raise DraftRefused("that premise crosses one of the game's hard lines")
    blocked = engine.check_world_prompt(premise)
    if blocked is not None:
        raise DraftRefused(f"its owner has asked that it not be used here: {blocked}")
    earlier = [e for e in svc.daily.entries() if e.serial == " ".join(serial.split())[:60]]
    earlier = [e for e in earlier if e.status != "retired"]
    hero: Character | None = (
        earlier[-1].world.cast[0] if earlier and earlier[-1].world.cast else None
    )
    asked = premise
    previously = ""
    if earlier:
        last = earlier[-1]
        asked = (
            f"{premise} This is the next chapter of a serial called {last.serial}. "
            f"The hero is the same person as before: {hero.name}, {hero.concept}."
            if hero is not None
            else premise
        )
        previously = " ".join(
            f"Chapter {e.chapter}, {e.world.title}: {e.world.goal}" for e in earlier[-3:]
        )
    meta = {"player_id": None, "table_id": None, "turn_id": f"daily-draft-{secrets.token_hex(4)}"}
    try:
        world, inspired = engine.stories.open_from_prompt(
            asked, rating=RATING, spend_line=line, world_id=f"daily-{secrets.token_hex(4)}",
            meta=meta, tier=tier,
        )  # fmt: skip
    except BuildRefused as refused:
        raise DraftRefused("the writer declined that premise") from refused
    except BuildFailed as failed:
        raise DraftRefused(f"no usable opening came back: {failed}") from failed
    if inspired:
        # Everything we put before everyone is our own.
        raise DraftRefused(f"it leans on {inspired}. A daily is original: try another premise")
    if engine.check_world_prompt(world.title) is not None:
        raise DraftRefused("its title is on the list of things not to use")
    if hero is not None and world.cast:
        # The same person, chapter after chapter: their name, what they are and how they look.
        world.cast[0] = replace(world.cast[0], name=hero.name, concept=hero.concept,
                                look=hero.look)  # fmt: skip
    try:
        spine = engine.stories.plan_now(
            world, form=FORM, rating=RATING, spend_line=line, tier=tier, previously=previously,
            meta=meta,
        )  # fmt: skip
    except (LLMError, PlanInvalid, BuildRefused) as failed:
        raise DraftRefused(
            f"no usable plan came back: {failed or type(failed).__name__}"
        ) from failed
    wrong = check(spine)
    if wrong:
        raise DraftRefused(wrong)
    made = svc.daily.get(svc.daily.add(serial, world, spine))
    assert made is not None
    return made


def _when(when: dict[str, bool]) -> str:
    """The choices an ending follows from, in words."""
    if not when:
        return "otherwise"
    return "if " + " and ".join(
        ("" if wanted else "not ") + key.replace("_", " ") for key, wanted in when.items()
    )


def describe(entry: Entry) -> str:
    """A chapter as the maker reads it before approving: what players see, and its endings."""
    world, spine = entry.world, entry.spine
    hero = world.cast[0] if world.cast else None
    lines = [
        f"#{entry.id}  {entry.serial}, chapter {entry.chapter}  [{entry.status}]",
        f"Title: {world.title}",
        f"Goal: {world.goal}",
        f"At stake: {world.stakes}",
        f"Hero: {hero.name}, {hero.concept}" if hero else "Hero: (none)",
        "",
        "It opens:",
        world.opening.narration,
        "",
        "First choices: " + "; ".join(choice.label for choice in world.opening.choices),
        "",
        "It can end (players are never shown this before they finish):",
    ]
    for ending in spine.endings:
        lines.append(f"  {ending.id}: {ending.title} ({_when(ending.when)}). {ending.sketch}")
        written = entry.previously.get(ending.id)
        if written:
            lines.append(f"      the next chapter opens: {written}")
    return "\n".join(lines)
