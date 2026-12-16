"""Writing a chapter of the Daily for the maker to read before anyone plays it.

A chapter is made the way a player's own world is made: one call for the opening, one for
the plan. It is kept as a draft. Nothing reaches a player until the maker has read it and
approved it, and a draft that leans on someone else's property is refused before that.
"""

from __future__ import annotations

import re
import secrets
import tomllib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from paracosm.community.daily import Entry
from paracosm.core.engine import Engine
from paracosm.core.stories import BuildFailed, BuildRefused
from paracosm.game.models import Character
from paracosm.game.planner import PlanInvalid
from paracosm.game.spine import Spine
from paracosm.llm.base import LLMError
from paracosm.paths import CONFIG_DIR
from paracosm.safety.classifier import classify

FORM = "daily"
RATING = "PG-13"  # the Daily is for everyone who plays here
FIRST_WEEK = CONFIG_DIR / "daily-first-week.toml"
KEPT = 8  # earlier chapters whose hidden truth the next chapter's writer is given whole
NAMES = 40  # and at most this many names from everything before


class DraftRefused(Exception):
    """This chapter cannot be made, and the words say why."""


def check(spine: Spine) -> str:
    """Why a plan cannot be a daily chapter, or an empty string if it can."""
    if len(spine.chapters) != 1:
        return f"a daily is one chapter, and this plan has {len(spine.chapters)}"
    if len(spine.endings) < 2:
        return "a daily needs at least two endings, or there is nothing to compare"
    return ""


# Words that open a sentence before a name without being part of it.
OPENERS = frozenset({
    "the", "a", "an", "and", "but", "or", "so", "yet", "for", "nor", "in", "on", "at", "by",
    "to", "of", "from", "with", "when", "while", "if", "then", "once", "only", "each",
    "every", "no", "not", "his", "her", "their", "its", "this", "that", "these", "those",
    "tonight", "now", "there", "here", "after", "before", "until", "as", "both", "all",
    "some", "one", "two", "old", "young", "poor", "mad",
})  # fmt: skip


def names_in(text: str, skip: frozenset[str] = frozenset()) -> list[str]:
    """The names a plan's own words use, in the order they first appear.

    A name here is a run of capitalised words. The word that opens a sentence counts only
    when another capitalised word follows it. It finds people and named places and things,
    which is what a later chapter must not muddle.
    """

    def named(word: str) -> bool:
        return len(word) > 2 and word[0].isupper() and not word.isupper()

    found: list[str] = []
    for sentence in re.split(r"(?<=[.!?;:])\s+", text):
        words = [
            re.sub(r"['\u2019]s$", "", word)
            for word in re.findall(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*", sentence)
        ]
        run: list[str] = []
        for at, word in enumerate([*words, ""]):
            fits = named(word) and word.lower() not in skip
            if fits and at == 0:
                fits = word.lower() not in OPENERS and len(words) > 1 and named(words[1])
            if fits:
                run.append(word)
                continue
            if run and " ".join(run) not in found:
                found.append(" ".join(run))
            run = []
    # "Corve" adds nothing beside "Ansel Corve".
    return [
        name for name in found
        if not any(name != other and set(name.split()) <= set(other.split()) for other in found)
    ]  # fmt: skip


def established(
    earlier: list[Entry], hero: Character | None, later: list[Entry] | None = None
) -> str:
    """What a serial's earlier chapters settled, for whoever writes the next one.

    Each chapter is planned on its own, and a writer left alone gives three strangers the
    same name and invents the hero's past afresh every night. So it is told what is
    already true, and which names are taken. ``later`` are chapters that come after the
    one being written (it is a rewrite): their names are taken too."""
    if not earlier:
        return ""
    lines = [
        f"Chapter {e.chapter}, {e.world.title}. {e.world.goal} What was true: {e.spine.truth}"
        for e in earlier[-KEPT:]
    ]
    skip = frozenset(hero.name.lower().split()) if hero is not None else frozenset()
    told = " ".join(e.spine.truth for e in [*earlier, *(later or [])])
    names = names_in(told, skip)[-NAMES:]
    if names:
        lines.append("Names the earlier chapters used: " + ", ".join(names) + ".")
    lines.append(
        "Keep every one of these true. Whoever or whatever returns from an earlier chapter "
        "is the same as before, under the same name. Anyone new has a name of their own: "
        "no first name or family name that an earlier chapter used. Do not retell the "
        "earlier chapters: this one stands alone for someone who missed them."
    )
    return "\n".join(lines)


def own_title(title: str, serial: str) -> str:
    """A chapter's own title, without the serial's name in front of it."""
    lead = re.match(re.escape(serial) + r"\s*[:,.\u2013\u2014-]+\s*(?=\S)", title, re.IGNORECASE)
    rest = title[lead.end() :] if lead else title
    return rest[:1].upper() + rest[1:]


def draft(
    engine: Engine, serial: str, premise: str, *, tier: str = "top", line: str = "starter_content"
) -> Entry:
    """Write the next chapter of a serial from a premise, and keep it as a draft."""
    svc = engine.svc
    premise = " ".join(premise.split())
    serial = " ".join(serial.split())[:60]
    if classify(premise, "world_prompt") is not None:
        raise DraftRefused("that premise crosses one of the game's hard lines")
    blocked = engine.check_world_prompt(premise)
    if blocked is not None:
        raise DraftRefused(f"its owner has asked that it not be used here: {blocked}")
    place = svc.daily.next_place(serial)
    live = [e for e in svc.daily.entries() if e.serial == serial and e.status != "retired"]
    live.sort(key=lambda e: e.chapter)
    earlier = [e for e in live if e.chapter < place]
    hero: Character | None = (
        earlier[-1].world.cast[0] if earlier and earlier[-1].world.cast else None
    )
    previously = established(earlier, hero, [e for e in live if e.chapter > place])
    frame = ""
    if earlier:
        # The game's own word on where this chapter sits, kept apart from the premise.
        frame = (
            f"This is chapter {place} of a serial called {serial}: one "
            "short story a night, each complete in itself. Its title is this chapter's own, "
            "without the serial's name in it."
        )
        if hero is not None:
            frame += f" The hero is the same person as before: {hero.name}, {hero.concept}."
        frame += "\n\nWHAT THE EARLIER CHAPTERS SETTLED\n" + previously
    meta = {"player_id": None, "table_id": None, "turn_id": f"daily-draft-{secrets.token_hex(4)}"}
    try:
        world, inspired = engine.stories.open_from_prompt(
            premise, rating=RATING, spend_line=line, world_id=f"daily-{secrets.token_hex(4)}",
            meta=meta, tier=tier, frame=frame,
        )  # fmt: skip
    except BuildRefused as refused:
        raise DraftRefused("the writer declined that premise") from refused
    except BuildFailed as failed:
        raise DraftRefused(f"no usable opening came back: {failed}") from failed
    if inspired:
        # Everything we put before everyone is our own.
        raise DraftRefused(f"it leans on {inspired}. A daily is original: try another premise")
    world.title = own_title(world.title, serial)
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
    made = svc.daily.get(svc.daily.add(serial, world, spine, premise=premise))
    assert made is not None
    return made


def read_week(path: Path | None = None) -> tuple[str, list[str]]:
    """A week's serial and its premises, from a file like ``config/daily-first-week.toml``."""
    try:
        with open(path or FIRST_WEEK, "rb") as fh:
            raw = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise DraftRefused(f"the week's file cannot be read: {exc}") from None
    serial = " ".join(str(raw.get("serial") or "").split())
    premises = [" ".join(str(p).split()) for p in raw.get("premises") or [] if str(p).strip()]
    if not serial or not premises:
        raise DraftRefused("the week's file needs a serial and at least one premise")
    return serial, premises


def week(
    engine: Engine, serial: str, premises: list[str], *, tier: str = "top",
    line: str = "starter_content", made: Callable[[Entry], None] | None = None,
) -> list[Entry]:  # fmt: skip
    """Write a week of a serial, one chapter after another, each told what came before.

    A premise the serial already has a chapter from is not written again. So a week that
    stopped part-way (a writer that declined, a key that ran dry) carries on where it
    stopped, a chapter the maker retired is written afresh in its own place, and a second
    week of the same serial follows the first."""
    svc = engine.svc
    serial = " ".join(serial.split())[:60]
    have = {e.premise for e in svc.daily.entries() if e.serial == serial and e.status != "retired"}
    written: list[Entry] = []
    for premise in premises:
        if " ".join(premise.split()) in have:
            continue
        entry = draft(engine, serial, premise, tier=tier, line=line)
        written.append(entry)
        if made is not None:
            made(entry)
    return written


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
        *([f"Written from: {entry.premise}"] if entry.premise else []),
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
