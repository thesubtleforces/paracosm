"""Pacing, in code: chapters close on time, the world pushes when play stalls, and every
story reaches its ending inside its budget.

The narrator is told what to do ("close this chapter now", "this is the final scene").
It never decides when.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from paracosm.game.mechanics import Resolution, pass_time
from paracosm.game.models import CampaignState, Objective
from paracosm.game.saga import place
from paracosm.game.spine import Ending, Spine

MAX_RECAP_SENTENCES = 8
MAX_RECAP_CHARS = 1100
STALL_TURNS = 2  # turns without progress before the world pushes
STALL_TURNS_SEASONED = 3  # for players who have finished a story before


@dataclass
class Direction:
    """What code tells the narrator about the shape of this scene."""

    mode: str = "scene"  # scene | ending
    directives: list[str] = field(default_factory=list)
    chapter_closed: bool = False
    ending: Ending | None = None
    pushed: bool = False


def chapter_count(state: CampaignState) -> int:
    """How many chapters this story has. While the rest of a plan is still being written
    the story's length is known even though its later chapters are not."""
    return max(len(state.chapters), int(state.notes.get("chapters", 0)))


def status_line(state: CampaignState) -> str:
    """The line under every scene, rendered by code:
    ``Chapter 2 of 3 · 1 of 3 bell clues · 2 days until the festival``."""
    parts: list[str] = []
    if state.saga is not None:
        parts.append(place(state.saga))
    chapter = state.current_chapter()
    if chapter is not None and state.chapters:
        parts.append(f"Chapter {state.chapter + 1} of {chapter_count(state)}")
        open_now = chapter.open_objectives()
        focus = (
            open_now[0] if open_now else (chapter.objectives[-1] if chapter.objectives else None)
        )
        if focus is not None:
            parts.append(objective_text(focus))
    if state.clock is not None:
        parts.append(clock_text(state))
    return " · ".join(parts)


def objective_text(objective: Objective) -> str:
    """A counted objective reads "1 of 3 bell clues"; a single task reads "Next: ..."."""
    if objective.total > 1 or objective.counted:
        return f"{objective.done} of {objective.total} {objective.label}"
    return f"Done: {objective.label}" if objective.complete else f"Next: {objective.label}"


def clock_text(state: CampaignState) -> str:
    clock = state.clock
    assert clock is not None
    if clock.left <= 0:
        return f"no {clock.unit} left until {clock.until}"
    unit = clock.unit[:-1] if clock.left == 1 and clock.unit.endswith("s") else clock.unit
    return f"{clock.left} {unit} until {clock.until}"


def quest_text(state: CampaignState) -> str:
    """The pinned quest message: the goal, the stakes and where things stand."""
    lines = [f"🎯 {state.goal}"]
    if state.stakes:
        lines.append(f"At stake: {state.stakes}")
    if state.saga is not None:
        lines.append(f"The saga: {state.saga.aim}")
    line = status_line(state)
    if line:
        lines.append(line)
    return "\n".join(lines)


MAX_PLACES = 12


def remember_place(state: CampaignState) -> None:
    """Keep the places a story has been, in the order they were first reached: the map."""
    place_now = " ".join(state.scene.location.split())[:80]
    if not place_now or (state.places and state.places[-1] == place_now):
        return
    state.places = [p for p in state.places if p != place_now][-(MAX_PLACES - 1) :] + [place_now]


def update_recap(state: CampaignState, sentence: str) -> None:
    """Keep a short rolling memory of what happened, oldest lines dropping off."""
    sentence = sentence.strip()
    if not sentence:
        return
    lines = [line for line in state.recap.split("\n") if line.strip()]
    lines.append(sentence)
    lines = lines[-MAX_RECAP_SENTENCES:]
    while len("\n".join(lines)) > MAX_RECAP_CHARS and len(lines) > 1:
        lines.pop(0)
    state.recap = "\n".join(lines)


def advance(
    state: CampaignState,
    spine: Spine | None,
    res: Resolution,
    *,
    seasoned: bool = False,
    more_coming: bool = False,
    clock_before: int | None = None,
) -> Direction:
    """Move the story's clockwork one turn. Call after the dice have been applied.

    Counts the turn, spends the clock, closes a chapter whose objectives are done or
    whose turns have run out, pushes when play has stalled, and calls the ending when the
    last chapter closes. If the clock runs out before the last chapter, the story does
    not stop in the middle: it is swept to the last chapter for one final act.

    ``more_coming`` says the story's full plan has not arrived yet, so its last known
    chapter must not be taken for the last one. ``clock_before`` is what the visible clock
    read before this turn's dice, so that the narrator can be told when it has moved.
    """
    out = Direction()
    took_time = res.check.kind != "question"
    if took_time:
        state.turn += 1
    chapter = state.current_chapter()
    if chapter is None:
        out.mode = "ending"
        out.ending = spine.pick_ending(state.flags) if spine else None
        return out
    if took_time:
        chapter.turns_used += 1
        pass_time(state, 1)

    clock = state.clock
    plan = spine.chapter(state.chapter) if spine else None
    out_of_turns = chapter.turns_used >= chapter.turn_limit
    out_of_time = clock is not None and clock.left <= 0
    hero_dead = bool(state.seats) and all(seat.dead for seat in state.seats)
    is_last = state.chapter >= len(state.chapters) - 1
    if clock is not None and clock_before is not None and 0 < clock.left < clock_before:
        out.directives.append(f"Time has moved on: it is now {clock_text(state)}. Show it passing.")

    if hero_dead:
        out.mode = "ending"
        out.ending = spine.endings[-1] if spine and spine.endings else None
        out.directives.append("The hero has died. This is the final scene: honour them.")
        return out

    if more_coming and is_last and not out_of_time and (chapter.complete or out_of_turns):
        # The rest of this story's plan is still being written. Hold the chapter open
        # for a turn instead of ending a story that has more to come.
        chapter.turn_limit = chapter.turns_used + 1
        state.notes["held"] = state.notes.get("held", 0) + 1
        out.directives.append(
            "Keep the scene moving toward what comes next. Do not conclude anything yet."
        )
        return out

    if out_of_time and not is_last and not more_coming:
        # Time is up with chapters still to play. Every story gets its finale: sweep the
        # hero to the last chapter, where one final act decides how it ends.
        assert clock is not None
        for skipped in state.chapters[state.chapter : -1]:
            skipped.closed = True
        out.chapter_closed = True
        state.chapter = len(state.chapters) - 1
        final = state.chapters[-1]
        final.turn_limit = final.turns_used + 1
        final_plan = spine.chapter(state.chapter) if spine else None
        out.directives.append(
            f"Time has run out: {clock.until} is upon them. Sweep the story forward to its "
            f'last chapter, "{final.title}"'
            + (f": {final_plan.premise}" if final_plan and final_plan.premise else ".")
            + " Say plainly what the lost time has cost. The hero has one last act: offer the "
            "choices that will decide how this ends."
        )
        state.turns_since_progress = 0
        return out

    if chapter.complete or out_of_turns or out_of_time:
        forced = not chapter.complete
        chapter.closed = True
        out.chapter_closed = True
        if forced:
            # The story does not wait: what was left undone is resolved by events, at a cost.
            for objective in chapter.objectives:
                objective.done = objective.total
            out.directives.append(
                "Events overtake the hero: " + (plan.push if plan and plan.push else
                "what they were seeking is forced into the open, at a cost to them.")
            )  # fmt: skip
        if is_last or out_of_time:
            out.mode = "ending"
            out.ending = spine.pick_ending(state.flags) if spine else None
            if out_of_time:
                out.directives.append("Time has run out. The story ends here, with what was done.")
            if spine and spine.finale:
                out.directives.append(f"The finale: {spine.finale}")
            if out.ending is not None:
                out.directives.append(f'The ending is "{out.ending.title}": {out.ending.sketch}')
            return out
        if plan and plan.exit:
            out.directives.append(f"This scene closes the chapter: {plan.exit}")
        state.chapter += 1
        nxt = state.current_chapter()
        nxt_plan = spine.chapter(state.chapter) if spine else None
        if nxt is not None:
            out.directives.append(
                f'Then open chapter {state.chapter + 1}, "{nxt.title}"'
                + (f": {nxt_plan.premise}" if nxt_plan and nxt_plan.premise else ".")
            )
        state.turns_since_progress = 0
        return out

    stall_after = STALL_TURNS_SEASONED if seasoned else STALL_TURNS
    if took_time and state.turns_since_progress >= stall_after:
        out.pushed = True
        state.turns_since_progress = 0
        out.directives.append(
            "The story has stalled. The world acts now: "
            + (plan.push if plan and plan.push else "a lead arrives, or danger finds the hero.")
            + " Make at least one choice work toward an open objective."
        )
    turns_left = chapter.turn_limit - chapter.turns_used
    if turns_left <= 1:
        out.directives.append("This chapter must close next turn: bring it to its turning point.")
    return out
