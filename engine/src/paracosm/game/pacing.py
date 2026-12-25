"""Pacing, in code: chapters close on time, the world pushes when play stalls, and every
story reaches its ending inside its budget.

The narrator is told what to do ("close this chapter now", "this is the final scene").
It never decides when.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from typing import Any

from paracosm.game.mechanics import Resolution, pass_time
from paracosm.game.models import SETTLED, CampaignState, Objective, PendingChoice
from paracosm.game.places import mark_place, place_index, place_now, same_place
from paracosm.game.saga import place
from paracosm.game.spine import Ending, FlagSpec, Spine, SpineChapter

# The story so far, a sentence a scene: what the narrator is given to stay true to, and
# what RECAP shows. Eight sentences were kept, and a story of twenty scenes was written to
# its end by a narrator that knew only its last third: read end to end, late scenes
# contradicted early ones. A whole story of the usual length is kept now. A long one still
# loses its oldest lines, which its arcs' own summaries hold.
MAX_RECAP_SENTENCES = 36
# A plan's way out of a chapter, and what the world does when a story stalls, are written
# before anything is played. Laid over a scene as they were written, they put a story's
# villain in one place and had him arrive from another a scene apart; took him away
# between two sentences, one move after he had agreed to go with the hero; sent him off
# past the people holding him, with a captive the story had never shown; and moved
# something off with nobody to move it (the owner's own story,
# read by six readers, 24 December 2026: both of its worst breaks sat where a chapter
# turned). They are where the story must come to. The scene gets there from where its
# people stand, and what has been played is never undone to make room.
FROM_HERE = (
    "It was written before anything was played. Get there from where this scene's people "
    "and things stand, on the page: whoever it needs elsewhere is shown going, by a way "
    "open to them, for a cause the hero can see. Nobody is in two places or gone between "
    "two sentences, and nobody and nothing comes into it that the story has not shown. "
    "What the action above did stands: the way out comes through it, never instead of it. "
    "Where what has been played makes a part of it impossible, what has been played wins, "
    "and the way out is bent to fit."
)
OPENS_FROM_HERE = (
    "It opens from where this scene leaves everyone: whoever its premise has somewhere "
    "else is shown on the way there, or the premise is bent to where they are."
)
# The clock runs on with the turns, and the line under a scene says what it reads. The
# scene was never told when it had moved: in one story two hours fell off it in four
# turns spent at one spot, and an ambulance four streets away took two of them.
TIME_SHOWN = (
    "Let this scene show that much time gone, in a clause (the light, a bell, a shift "
    "changing, the tide): what the hero did took it, or the world moved on while they did."
)
BY_WHAT_IS_THERE = (
    "It comes through people and things the story has already shown, from where they "
    "stand: anyone new is shown arriving, and nothing moves with nobody to move it."
)
# The moment of a decision, the last scene and an ending's sketch were written before
# anything was played, as the ways out were. With the ways out fitted to the scene, the
# fault moved to them. Two stories played for real and read cold that night: a last scene
# set five people down where the player's own moves had not left them (someone the hero
# had kept out of harm's way on a roll that worked was in the villain's hands; three
# stood on a roof ahead of a hero who had barred the only stair behind her), and an
# ending kept for the hero a thing the player had just bargained away on a roll that
# worked.
STAGED_FROM_HERE = (
    "It was written before anything was played. Stage it where this scene's people and "
    "things stand: whoever it needs from elsewhere is shown arriving, by a way open to "
    "them, or it is played without them. Nobody is in two places, and nobody the hero has "
    "got out of harm's way is back in it. Where what has been played makes a part of it "
    "impossible, what has been played wins: the moment is bent to fit, and it still puts "
    "its decision."
)
AS_STAGED = "It has been staged: the place and the people stay as the last scene showed them."
AS_PLAYED = (
    "The sketch was written before anything was played, and it closes the story that was "
    "played. What the hero did, won, promised and bargained for stands, on the terms they "
    "set: where the sketch says otherwise, the sketch gives way, and nothing is taken "
    "back from them to make it fit. Nobody is anywhere the story has not shown them going."
)
MAX_RECAP_CHARS = 4800
LATEST_SENTENCES = 3  # how much of it a card of the story shows: where it was left
STALL_TURNS = 2  # turns without progress before the world pushes
STALL_TURNS_SEASONED = 3  # for players who have finished a story before
MAX_FINALE_BEATS = 3  # a story's last decisions are put in at most this many scenes
# The scenes that are staged: a decision put to the player in a scene of its own, written
# in two parts, with each choice it puts on offer and a way to refuse beside them.
STAGED = ("crossroads", "finale")
PUT = "put:"  # note: how many scenes have put a choice early (one, and one for each aside)
# How many times a decision is put again to a player who answers it with something else,
# before whatever they do next is taken for their answer. It was once. A player who goes on
# talking inside a decision is playing it, and the game settled it for them: an early
# choice "turned down" by someone who had typed that they meant to take it, and endings
# that chose (an independent reader's worst finds in six of twelve real stories, 24
# December 2026). A tap is always an answer, so nobody is kept from one.
MAX_ASIDES = 5
# A chapter whose time ran out with its work undone had that work done for the hero by
# events, at once. Its doing is first put to the player, once, as a scene of its own
# (``LAST_CALL``): the same reader's other worst find was the act a story had built to
# going by without them.
CALLED = "called:"  # note: a chapter whose last moment has been put to the player
CALLS = "calls"  # note: how many turns such moments have added to a story
LAST_CALL = (
    "The chapter's time is up and its work is not done: {undone}. This scene is the last "
    "moment for it, and it is the hero's to take. Show the result of the action above, "
    "then put the doing of that work squarely in front of them: the first choice is the "
    "act itself, marked with its objective, and it simply works (stat none). Nothing "
    "else is settled here. If they do anything else, the story moves on without it."
)
LAST_ASIDE = " It cannot be put off again."
LAST_CHANCE = " (last chance)"  # in the line under a scene, after the work not done
OVERTAKEN = "Overtaken by events"  # in the same line, before a task that events closed
EARNED = (
    "The hero did what the moment asked of them, and the chapter closes on that act: show "
    "what it did, in full. Anything else of the chapter's work that was still undone stays "
    "undone, and the scene claims no more for them than they did."
)


@dataclass
class Direction:
    """What code tells the narrator about the shape of this scene."""

    mode: str = "scene"  # scene | crossroads | finale | ending
    directives: list[str] = field(default_factory=list)
    chapter_closed: bool = False
    ending: Ending | None = None
    pushed: bool = False
    # In a staged scene (``STAGED``): the tracked choices it puts to the player, by key.
    decisions: list[str] = field(default_factory=list)
    # The staged scene puts a decision the player has already read being put: it is come
    # back to, not staged a second time.
    again: bool = False
    # The story has moved on without waiting for the hero: a chapter closed with its work
    # undone, or the clock ran out. How they come to where the scene has them is then told
    # in full, and never as something they did.
    overtaken: bool = False


def steered(direction: Direction) -> dict[str, Any]:
    """How code steered one scene, for the story's own journal: only what was out of the
    ordinary. It is what a maker reads to see where a story was moved along and why (a
    chapter closed, a last moment put, a decision come back to, events overtaking)."""
    note: dict[str, Any] = {} if direction.mode == "scene" else {"mode": direction.mode}
    for part in ("chapter_closed", "pushed", "again", "overtaken"):
        if getattr(direction, part):
            note[part] = True
    if direction.decisions:
        note["decisions"] = list(direction.decisions)
    return note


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
        # What is still to do; or, with nothing left to do, what was missed before what
        # was done.
        missed = [o for o in chapter.objectives if o.lost]
        closed = missed[0] if missed else (chapter.objectives[-1] if chapter.objectives else None)
        focus = open_now[0] if open_now else closed
        if focus is not None:
            # A player is told when the next move is the last there is for it: a narrator
            # was, and four players in six went on to do something else.
            parts.append(objective_text(focus) + (LAST_CHANCE if last_moment(state) else ""))
    if state.clock is not None:
        parts.append(clock_text(state))
    return " · ".join(parts)


def last_moment(state: CampaignState) -> bool:
    """Whether the scene on screen is a chapter's last moment: its work is not done, the
    doing of it has been put to the player, and their next move closes the chapter."""
    chapter = state.current_chapter()
    return (
        chapter is not None
        and not chapter.complete
        and bool(state.notes.get(CALLED + str(state.chapter)))
        and chapter.turn_limit - chapter.turns_used <= 1
    )


def objective_text(objective: Objective) -> str:
    """A counted objective reads "1 of 3 bell clues"; a single task reads "Next: ...". One
    that events closed keeps its own count, or reads "Overtaken by events: ...": never
    "Done". It says what closed the task and nothing of how it came out, because that is
    all the game knows. (It read "Missed", and then "Out of your hands", under scenes in
    which events had just brought the hero to the very place the task named: what events
    close is not always lost. Two stories read cold, 24 December 2026.)"""
    if objective.total > 1 or objective.counted:
        return f"{objective.done} of {objective.total} {objective.label}"
    if objective.lost:
        return f"{OVERTAKEN}: {objective.label}"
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


def remember_place(state: CampaignState) -> str:
    """Keep the places a story has been, the newest last: the map. Returns the place when
    the story has just come to it, and nothing when it is where it was: a scene says
    where it is, over its words, only when that has changed."""
    place_now = " ".join(state.scene.location.split())[:80]
    if not place_now or (state.places and same_place(state.places[-1], place_now)):
        return ""
    kept = [p for p in state.places if not same_place(p, place_now)]
    state.places = kept[-(MAX_PLACES - 1) :] + [place_now]
    return place_now


def come_to(state: CampaignState, spine: Spine | None, location: str) -> str:
    """A scene has said where it is. Returns the place when the story has just come to
    it, for the line over the scene, and nothing while it is where it was. A place of the
    plan's that the story comes to is found on its map from then on.

    Where it was includes the plan's own name for the place the story is already in. A
    story opens under its opening's words for it ("The foot of the lighthouse stair"),
    and the narrator then heads its scenes with the plan's name ("The lighthouse stair").
    Played for real, three stories in six told the player over their second scene that
    they had come to the place they were standing in.
    """
    if location:
        here = place_now(state, spine)
        named = place_index(location, spine.places) if spine is not None else None
        if here is not None and named == here and state.places:
            state.places[-1] = " ".join(location.split())[:80]  # the same place, renamed
        state.scene.location = location
    place = remember_place(state)
    if place:
        mark_place(state, spine)
    return place


def latest(state: CampaignState) -> str:
    """Where a story was left: the last few sentences of what has happened in it."""
    lines = [line for line in state.recap.split("\n") if line.strip()]
    return "\n".join(lines[-LATEST_SENTENCES:])


def update_recap(state: CampaignState, sentence: str) -> None:
    """Keep the story so far, a sentence a scene, the oldest lines dropping off a story
    longer than is kept."""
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
    last chapter closes. Before the ending comes the finale: the story's last decisions,
    staged as a scene of their own (``finale_due``). A choice the plan puts early is
    staged the same way where its chapter closes (``_crossroads``), and the chapter closes
    on the answer. The last of the clock is kept for
    the last chapter (``mechanics.tick_clock``); should it run out sooner all the same,
    the story is swept to the last chapter and not stopped in the middle.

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
    if not took_time and spine is not None and finale_open(state):
        # A question asked at the finale is answered there. It is nobody's answer to the
        # decision, so the decision still stands and nothing ends.
        out.mode = "finale"
        out.again = True
        out.decisions = live_flags(state, spine)
        state.notes["finale_put"] = len(out.decisions)
        out.directives.append(
            "The finale stands. Answer inside the moment, then put the same decision "
            "again, with the same people still waiting on it: "
            + (spine.finale or "the moment everything has been leading to.")
            + f" {AS_STAGED}"
        )
        return out
    waiting = None if took_time else crossroads_open(state, spine)
    if waiting is not None:
        # A question asked where a choice has been put is answered there. It is nobody's
        # answer to the choice, so the choice still stands and the chapter stays open.
        out.mode = "crossroads"
        out.again = True
        out.decisions = [waiting.key]
        out.directives.append(
            "The decision stands. Answer inside the moment, then put the same decision "
            "again, with the same people still waiting on it."
        )
        return out
    moved = 0
    if took_time:
        chapter.turns_used += 1
        moved = pass_time(state, 1)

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
        passed = crossroads_open(state, spine)
        if passed is not None:
            # A choice was put and the clock has answered for the hero: it is not put again.
            state.notes[SETTLED + passed.key] = 1
        for skipped in state.chapters[state.chapter : -1]:
            skipped.closed = True
        out.chapter_closed = True
        out.overtaken = True
        state.chapter = len(state.chapters) - 1
        state.tried = []
        # The "one last act" this scene offers is the last chapter's last moment.
        state.notes[CALLED + str(state.chapter)] = 1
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
        called = CALLED + str(state.chapter)
        if forced and took_time and not state.notes.get(called):
            # The chapter's time is up and its work is not done. It is put to the player
            # once, squarely, and the chapter is held open for the one turn that takes it.
            state.notes[called] = 1
            state.notes[CALLS] = int(state.notes.get(CALLS, 0)) + 1
            chapter.turn_limit = chapter.turns_used + 1
            state.turns_since_progress = 0
            out.pushed = True  # its lead simply works, as a push's does
            undone = ", ".join(o.label for o in chapter.objectives if o.done < o.total)
            if out_of_time:
                out.directives.append(f"Time is all but gone: {clock_text(state)}.")
            out.directives.append(LAST_CALL.format(undone=undone))
            return out
        if forced:
            if res.progressed:
                # They took the moment: the chapter closes on what they did. What they did
                # is counted, as any step is. The rest of the chapter's work is closed
                # with it and keeps its own count: all of it used to be counted as done,
                # and a line that read "2 of 2" stood over a scene in which the second
                # had just been lost (a story read cold, 24 December 2026).
                for objective in chapter.objectives:
                    objective.lost = not objective.complete
                out.directives.append(EARNED)
            else:
                # The story does not wait: what was left undone is resolved by events, at
                # a cost. It is closed, and it is not counted as done.
                for objective in chapter.objectives:
                    objective.lost = not objective.complete
                out.overtaken = True
                out.directives.append(
                    "Events overtake the hero: " + (_push(state, plan) or
                    "what they were seeking is forced into the open, at a cost to them.")
                    + f" {BY_WHAT_IS_THERE}"
                )  # fmt: skip
        # The choice the plan puts where this chapter closes, if it puts one (never where
        # the last one does): this scene stages it, or the action above was its answer
        # and the chapter closes on what that does.
        crossed = _crossroads(state, spine, res, out)
        if crossed == "put":
            return out
        decided = crossed == "answered"
        aside = (is_last or out_of_time) and finale_aside(state, spine, res)
        if aside or ((is_last or out_of_time) and finale_due(state, spine, res.flag_set)):
            # The story's last decision is put to the player in a scene of its own before
            # anything ends. The chapter is held open for the one turn that answers it.
            assert spine is not None
            beats = int(state.notes.get("finale", 0))
            asides = int(state.notes.get("finale_held", 0)) + 1
            if aside:
                state.notes["finale_held"] = asides
            else:
                state.notes["finale"] = beats + 1
            out.mode = "finale"
            out.decisions = live_flags(state, spine)
            state.notes["finale_put"] = len(out.decisions)
            chapter.turn_limit = chapter.turns_used + 1
            state.turns_since_progress = 0
            if out_of_time:
                out.directives.append(
                    f"Time is all but gone: {clock_text(state)}. This is the last moment."
                )
            if aside:
                out.again = True
                out.directives.append(
                    "The finale stands. The action above was not an answer to it: show what "
                    "it did, in the same place with the same people, then put the same "
                    "decision again." + (LAST_ASIDE if asides >= MAX_ASIDES else "")
                )
            elif beats:
                out.directives.append(
                    "The finale goes on, in the same place with the same people. The action "
                    "above settled one part of it: show what that does. One thing is still "
                    "undecided, and this scene puts it."
                )
            else:
                out.directives.append(
                    f"The finale: {spine.finale} {STAGED_FROM_HERE}"
                    if spine.finale
                    else "The finale: the moment everything has been leading to."
                )
            return out
        chapter.closed = True
        out.chapter_closed = True
        if is_last or out_of_time:
            out.mode = "ending"
            out.ending = spine.pick_ending(state.flags) if spine else None
            if out_of_time:
                out.directives.append("Time has run out. The story ends here, with what was done.")
            if state.notes.get("finale"):
                if res.flag_set:
                    answer = "and the action above is the hero's answer to it"
                elif not state.notes.get("finale_put"):
                    # It put no tracked choice: there was nothing to take or turn down.
                    answer = "and the action above is what the hero did there"
                elif int(state.notes["finale"]) > 1:
                    answer = (
                        "and the hero turned down the last choice it put: the action above "
                        "is their answer"
                    )
                else:
                    answer = (
                        "and the hero took none of the choices it offered: the action above "
                        "is their answer"
                    )
                out.directives.append(
                    f"The finale has been played, {answer}. Do not stage it again: show "
                    "what that answer does."
                )
            elif spine and spine.finale:
                out.directives.append(f"The finale: {spine.finale}")
            if out.ending is not None:
                out.directives.append(
                    f'The ending is "{out.ending.title}": {out.ending.sketch} {AS_PLAYED}'
                )
            return out
        if plan and plan.exit and not decided:
            # (A chapter that closed on a decision has played its closing beat already:
            # the scene that put it.)
            out.directives.append(
                f"This scene closes the chapter. The plan's way out of it: {plan.exit} {FROM_HERE}"
            )
        state.chapter += 1
        state.tried = []  # what was tried belongs to the chapter it was tried in
        nxt = state.current_chapter()
        nxt_plan = spine.chapter(state.chapter) if spine else None
        if nxt is not None:
            out.directives.append(
                f'Then open chapter {state.chapter + 1}, "{nxt.title}"'
                + (
                    f": {nxt_plan.premise} {OPENS_FROM_HERE}"
                    if nxt_plan and nxt_plan.premise
                    else "."
                )
            )
        if clock is not None and clock.left <= 1 and state.chapter >= len(state.chapters) - 1:
            # The last chapter opens on the last of the time, and gets the whole of it.
            clock.turns_into_step = 0
        state.turns_since_progress = 0
        return out

    stall_after = STALL_TURNS_SEASONED if seasoned else STALL_TURNS
    if took_time and state.turns_since_progress >= stall_after:
        out.pushed = True
        state.turns_since_progress = 0
        out.directives.append(
            "The story has stalled. The world acts now: "
            + (_push(state, plan) or "something that has not happened in this story before: a "
               "new lead arrives from an unexpected quarter, or danger comes closer.")
            + f" {BY_WHAT_IS_THERE}"
            + " The world hands the hero this lead: bring the next step of an open "
            "objective within reach, and offer the act that does it as a choice that simply "
            "works (stat none)."
        )  # fmt: skip
    turns_left = chapter.turn_limit - chapter.turns_used
    if turns_left <= 1:
        out.directives.append("This chapter must close next turn: bring it to its turning point.")
    if moved and clock is not None and clock.left > 0:
        out.directives.append(
            f"The clock has just moved: it reads {clock_text(state)}. {TIME_SHOWN}"
        )
    return out


def count_shown(
    state: CampaignState, res: Resolution, direction: Direction, objective_id: str | None
) -> bool:
    """Count a step that the scene itself showed the hero's action to have done. Returns
    whether one was counted.

    What a move may earn is settled before its scene is written: by the mark on the
    choice that was tapped, or by the referee for typed words. What the move then does
    is settled by the scene. Once a step was counted only for the doing of it, the two
    stopped agreeing the other way: in 18 scenes of 62 a move that had not been marked
    found, reached or finished a counted thing, on a roll that worked, and the line under
    the scene stayed where it was ("0 of 3" under three finds, and "0 of 3 reached" with
    the hero standing at the first of them. Two stories read cold, 24 December 2026).

    So the narrator says, with the scene, whether the action did one more of what an open
    objective counts (``SceneDraft.earned``), and it is counted here: one step, for an
    action that worked, in an ordinary scene, where none was counted beforehand. Never
    for a question, a failure or something that could not be done; never where a chapter
    turns, a decision is staged or the story ends. A chapter whose work is finished this
    way turns on the next scene, as it does when the last step is taken any other way.
    """
    objective = state.objective(objective_id)  # open, and of the chapter being played
    worked = res.roll is None or res.success
    if (
        objective is None
        or direction.mode != "scene"
        or direction.chapter_closed
        or res.progressed
        or res.check.kind != "action"
        or res.check.impossible
        or not worked
    ):
        return False
    objective.done += 1
    state.turns_since_progress = 0
    return True


def live_flags(state: CampaignState, spine: Spine | None) -> list[str]:
    """The tracked choices still open that could change how this story ends.

    A choice is live when, for some way the other open ones might go, saying yes to it
    gives a different ending from saying no. Once the ending no longer depends on a
    choice, putting it to the player would be asking them to decide nothing.
    """
    if spine is None:
        return []
    open_keys = [
        f.key for f in spine.flags if state.flags.get(f.key) is False and not state.settled(f.key)
    ]
    live: list[str] = []
    for key in open_keys:
        others = [k for k in open_keys if k != key]
        for combo in product((False, True), repeat=len(others)):
            base = {**state.flags, **dict(zip(others, combo, strict=True))}
            yes = spine.pick_ending({**base, key: True})
            no = spine.pick_ending({**base, key: False})
            if yes is not no:
                live.append(key)
                break
    return live


def finale_room(state: CampaignState) -> int:
    """How many turns past its chapters a story may run, and no more: a finale scene for
    each decision the finale has to put (one at least), and one for typed words that
    answered none; and the same two for a choice that was put early, where its chapter
    closed. Whatever holds a story to its length (a test, the nightly check) allows it
    this."""
    early = [int(count) for key, count in state.notes.items() if key.startswith(PUT)]
    planned = min(MAX_FINALE_BEATS, max(1, len(state.flags) - len(early))) + 1 + 2 * len(early)
    # And what this story's player has in fact taken beyond that: each further time they
    # answered a decision with something else, and each chapter's last moment put to them.
    asides = max(0, int(state.notes.get("finale_held", 0)) - 1) + sum(
        max(0, count - 2) for count in early
    )
    return planned + asides + int(state.notes.get(CALLS, 0))


def crossroads_open(state: CampaignState, spine: Spine | None) -> FlagSpec | None:
    """The choice a scene has put where this chapter closes, while it waits for its answer."""
    flag = spine.early_flag(state.chapter + 1) if spine is not None else None
    return flag if flag is not None and state.notes.get(PUT + flag.key) else None


def _crossroads(state: CampaignState, spine: Spine | None, res: Resolution, out: Direction) -> str:
    """Put, or settle, the choice the plan holds for the close of the chapter being played.
    Returns "put" when this scene is the one that puts it (the chapter then stays open for
    the one turn that answers it), "answered" when the action just taken was its answer,
    and nothing when no choice waits here.

    Until now every choice a story tracks was put in its finale, so nothing a player
    decided could be lived with: the story ended on it. One of a plan's two is now put
    where an earlier chapter closes, as a scene of its own like the finale's, and what was
    chosen is told to the narrator in every scene after (``narrator.flag_lines``).

    A tap is an answer: the choice taken, or the way of refusing. Typed words that settle
    nothing get the choice put once more, as at the finale, and after that anything is
    an answer: a story cannot be kept from moving on.
    """
    flag = spine.early_flag(state.chapter + 1) if spine is not None else None
    chapter = state.current_chapter()
    if spine is None or flag is None or chapter is None or flag.key not in state.flags:
        return ""
    put = int(state.notes.get(PUT + flag.key, 0))
    taken = bool(state.flags.get(flag.key))
    if taken and not put:
        # It came up by itself in an earlier scene and was taken there. Nothing is left
        # to put, and what it changed has been told since.
        state.notes[SETTLED + flag.key] = 1
        return ""
    # (Words that say no to it are an answer, as a tap on the way of refusing is.)
    refused = res.check.refuses == flag.key
    passed_by = (
        1 <= put <= MAX_ASIDES and not taken and not refused and res.check.source == "referee"
    )
    if not put or passed_by:
        state.notes[PUT + flag.key] = put + 1
        out.mode = "crossroads"
        out.decisions = [flag.key]
        chapter.turn_limit = chapter.turns_used + 1
        plan = spine.chapter(state.chapter)
        if passed_by:
            out.again = True
            out.directives.append(
                "The decision stands. The action above was not an answer to it: show what "
                "it did, in the same place with the same people, then put the same "
                "decision again." + (LAST_ASIDE if put >= MAX_ASIDES else "")
            )
        else:
            out.directives.append(
                "This chapter closes on a decision, and this scene puts it: "
                + ((plan.exit if plan is not None else "") or flag.meaning)
                + f" {STAGED_FROM_HERE}"
            )
        return "put"
    state.notes[SETTLED + flag.key] = 1
    after = flag.taken if taken else flag.refused
    if taken:
        said = (
            f'The hero took the choice the last scene put: "{spine.flag_lead(flag.key)}" '
            f"({flag.meaning}). It is done, and cannot be undone."
        )
    else:
        said = (
            f"The hero turned down the choice the last scene put ({flag.meaning}): the "
            "action above is their answer, and the choice will not come again."
        )
    out.directives.append(
        said + (f" From here on: {after}" if after else "") + " Show it take hold as the "
        "chapter closes."
    )
    return "answered"


def finale_open(state: CampaignState) -> bool:
    """Whether the finale has been staged and is still waiting for its answer."""
    chapter = state.current_chapter()
    return bool(state.notes.get("finale")) and chapter is not None and not chapter.closed


def finale_aside(state: CampaignState, spine: Spine | None, res: Resolution) -> bool:
    """Whether a move at the finale was something else than an answer to it, the first time.

    A tap is an answer: a choice taken, or the way of refusing. Words the player typed may
    not be. Played for real, "I look closely for anything that does not belong", typed at
    the last decision, was taken for a refusal of everything and given the worst ending.
    Typed words that settle none of the finale's choices get one more scene, in which the
    decision is put again. Once: a story cannot be kept from ending.
    """
    return (
        spine is not None
        and finale_open(state)
        and int(state.notes.get("finale_held", 0)) < MAX_ASIDES
        and res.check.source == "referee"
        and not res.flag_set
        and not res.check.refuses  # typed words that say no are an answer
        and bool(live_flags(state, spine))
    )


def finale_due(state: CampaignState, spine: Spine | None, answered: str | None = None) -> bool:
    """Whether a decision of the story's finale has still to be put to the player.

    Every story with a finale in its plan gets it as a scene: the tracked choices are
    offered there, where the decision exists. Played for real without it, a story's heart
    was told in its ending and never played, and a choice offered scenes early gave an
    ending nobody had chosen.

    The finale goes on for another scene only when the player's answer settled one of its
    choices (``answered``) and another, still open, could change the ending. A story's
    tracked choices are often two separate decisions (spare the enemy; shield the
    traitor). Played for real with one scene for both, a player who took the first was
    given an ending that had also decided the second for them. Anything else the player
    does at the finale is their answer to all of it.
    """
    if spine is None:
        return False
    beats = int(state.notes.get("finale", 0))
    if not beats:
        return bool(spine.finale or live_flags(state, spine))
    return beats < MAX_FINALE_BEATS and bool(answered) and bool(live_flags(state, spine))


def _push(state: CampaignState, plan: SpineChapter | None) -> str:
    """A chapter's planned push, the first time it is wanted. It is one event, and it
    happens once: asked for again, the narrator has the same person say the same line."""
    key = f"pushed_{state.chapter}"
    used = state.notes.get(key, 0)
    state.notes[key] = used + 1
    return plan.push if plan is not None and plan.push and not used else ""


def hand_over_lead(choices: list[PendingChoice]) -> bool:
    """After a push, the first choice toward an objective simply works: the world has
    handed the player that lead. Returns whether there was one.

    A run of failed rolls is part of the game, and nothing gained for six turns or nine
    is not. The player still has to take the lead; taking it cannot fail.
    """
    for choice in choices:
        if choice.objective and not choice.sets_flag:
            choice.stat, choice.difficulty, choice.risk, choice.attack = None, None, "none", False
            return True
    return False
