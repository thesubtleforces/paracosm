"""Dice and consequences, in code.

The order is fixed and is the point: a check is committed (who, which stat, which step of
the difficulty scale, what failure costs), then every die the turn needs is rolled and
written down, and only then is anything narrated. The narrator is told what happened; it
never decides it.

Ported from the classic edition's ``dice.md`` and ``combat.md``:
d20 + stat against 8 / 11 / 14 / 17 / 20; a natural 20 succeeds with a flourish and a
natural 1 fails with a complication; advantage and disadvantage cancel one for one.
"""

from __future__ import annotations

import copy
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from paracosm.game.models import (
    DC,
    DIFFICULTIES,
    NEAR_MISS,
    RISKS,
    ROLL_MODES,
    STATS,
    SUCCESSES,
    THREAT_TIERS,
    TRIED_KEPT,
    CampaignState,
    Character,
    PendingChoice,
    Threat,
)

DEATH_SAVE_DC = 14


class Dice:
    """Real dice. Tests pass a seeded generator; play uses the system's."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.SystemRandom()

    def d(self, sides: int) -> int:
        return self._rng.randint(1, sides)


@dataclass(frozen=True)
class Check:
    """What is being attempted and what it can cost, fixed before any die is rolled."""

    seat: str
    intent: str = ""
    kind: str = "action"  # action | question | rest
    stat: str | None = None  # None means no roll
    difficulty: str | None = None
    mode: str = "normal"
    risk: str = "none"
    objective: str | None = None
    sets_flag: str | None = None
    attack: bool = False
    impossible: bool = False
    source: str = "choice"  # choice (committed with the last scene) | referee
    committed_seq: int = 0
    # A decision the player's own words turn down. A tap on the way of refusing is an
    # answer by what it is; typed words have to be read for it.
    refuses: str | None = None

    def __post_init__(self) -> None:
        if self.stat is not None and self.stat not in STATS:
            raise ValueError(f"unknown stat: {self.stat}")
        if self.difficulty is not None and self.difficulty not in DIFFICULTIES:
            raise ValueError(f"unknown difficulty: {self.difficulty}")
        if self.mode not in ROLL_MODES:
            raise ValueError(f"unknown roll mode: {self.mode}")
        if self.risk not in RISKS:
            raise ValueError(f"unknown risk: {self.risk}")

    @property
    def rolls(self) -> bool:
        return self.kind == "action" and not self.impossible and self.stat is not None


@dataclass(frozen=True)
class Roll:
    dice: tuple[int, ...]
    kept: int
    modifier: int
    total: int
    dc: int
    outcome: str
    mode: str = "normal"

    @property
    def success(self) -> bool:
        return self.outcome in SUCCESSES


@dataclass
class Resolution:
    """Everything the dice decided this turn. Saved before the scene is written."""

    check: Check
    roll: Roll | None = None
    outcome: str = "none"  # none | one of OUTCOMES
    fought: bool = False  # the roll was an attack against the scene's threat
    damage_taken: int = 0
    damage_dealt: int = 0
    threat_defeated: bool = False
    healed: int = 0
    clock_ticks: int = 0  # setbacks that cost time (each runs the clock on by part of a step)
    progressed: str | None = None
    flag_set: str | None = None
    complication: bool = False
    flourish: bool = False
    downed: bool = False
    died: bool = False
    death_save: Roll | None = None
    extra_dice: dict[str, list[int]] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.outcome in SUCCESSES

    @property
    def echo(self) -> str:
        """The single word the narrator must repeat back."""
        if self.outcome == "none":
            return "none"
        return "success" if self.success else "failure"

    @property
    def cost(self) -> bool:
        """Whether this turn cost the hero something: harm, time or a new problem."""
        return bool(self.damage_taken or self.clock_ticks or self.complication)


def outcome_of(kept: int, total: int, dc: int) -> str:
    """What one die means. A natural 20 always works and a natural 1 never does. Between
    them: clean by five or more, a success on the mark, a near miss that works at a cost,
    a plain failure, and a bad one. The bands below the mark each sit a near miss lower
    than they did, so that a plain failure is still the common kind."""
    if kept == 20:
        return "critical"
    if kept == 1:
        return "fumble"
    margin = total - dc
    if margin >= 5:
        return "strong"
    if margin >= 0:
        return "success"
    if margin >= -NEAR_MISS:
        return "narrow"
    if margin <= -(NEAR_MISS + 5):
        return "hard_failure"
    return "failure"


def needed(modifier: int, dc: int) -> int:
    """What the die itself has to show for a clean success, the skill already counted in.
    Never under 2 or over 20: a 1 always fails and a 20 always works."""
    return min(20, max(2, dc - modifier))


def chance(modifier: int, dc: int, mode: str = "normal") -> int:
    """The chance in a hundred that a roll works at all, cleanly or at a cost: the share
    of the die's faces that do, or of the pairs of faces when two dice are thrown and the
    better or the worse is kept. Never 0 or 100, because neither is ever true."""
    works = [outcome_of(face, face + modifier, dc) in SUCCESSES for face in range(1, 21)]
    if mode == "normal":
        share = sum(works) / 20
    else:
        keep = max if mode == "advantage" else min
        pairs = [works[keep(a, b)] for a in range(20) for b in range(20)]
        share = sum(pairs) / 400
    return min(99, max(1, round(share * 100)))


def effective_mode(check_mode: str, character: Character, stat: str) -> str:
    """Advantage and disadvantage from every source cancel one for one."""
    score = {"advantage": 1, "disadvantage": -1}.get(check_mode, 0)
    if "wounded" in character.conditions and stat in ("might", "agility"):
        score -= 1
    if "frightened" in character.conditions and stat in ("presence", "spirit"):
        score -= 1
    if "dazed" in character.conditions:
        score -= 1
    return "advantage" if score > 0 else "disadvantage" if score < 0 else "normal"


def roll_d20(dice: Dice, modifier: int, dc: int, mode: str = "normal") -> Roll:
    if mode == "normal":
        rolled: tuple[int, ...] = (dice.d(20),)
        kept = rolled[0]
    else:
        rolled = (dice.d(20), dice.d(20))
        kept = max(rolled) if mode == "advantage" else min(rolled)
    total = kept + modifier
    return Roll(rolled, kept, modifier, total, dc, outcome_of(kept, total, dc), mode)


def test_of(
    state: CampaignState,
    character: Character,
    stat: str,
    difficulty: str | None,
    attack: bool,
    mode: str = "normal",
) -> tuple[int, str]:
    """What a roll is against, and whether it is thrown with one die or the better or
    worse of two. An attack is against the threat in the scene; anything else against its
    step on the fixed scale."""
    threat = state.scene.threat
    dc = threat.defense if attack and threat is not None else DC[difficulty or "routine"]
    return dc, effective_mode(mode, character, stat)


def choice_chance(state: CampaignState, character: Character, choice: PendingChoice) -> int | None:
    """The chance that a choice works for this hero, worked out as its roll will be. None
    for a choice that is not rolled for: it simply works."""
    if choice.stat is None:
        return None
    dc, mode = test_of(state, character, choice.stat, choice.difficulty, choice.attack)
    return chance(character.modifier(choice.stat), dc, mode)


def make_threat(name: str, tier: str) -> Threat:
    numbers = THREAT_TIERS.get(tier) or THREAT_TIERS["mook"]
    safe_tier = tier if tier in THREAT_TIERS else "mook"
    return Threat(
        name=name[:40], tier=safe_tier, defense=numbers["defense"], hp=numbers["hp"],
        die=numbers["die"],
    )  # fmt: skip


def resolve(state: CampaignState, character: Character, check: Check, dice: Dice) -> Resolution:
    """Roll every die this turn needs and work out what follows. Changes nothing."""
    res = Resolution(check=check)
    threat = state.scene.threat
    advances = state.objective(check.objective) is not None

    if check.kind == "rest":
        chapter_key = f"rested_{state.chapter}"
        if not state.notes.get(chapter_key):
            healed = dice.d(6)
            res.extra_dice["rest"] = [healed]
            res.healed = min(healed, max(0, character.hp_max - character.hp))
        res.clock_ticks = 1 if state.clock else 0
        return res

    if not check.rolls:
        # A certain action can still move the story on; an impossible one cannot.
        if check.kind == "action" and not check.impossible:
            res.progressed = check.objective if advances else None
            res.flag_set = check.sets_flag if check.sets_flag in state.flags else None
        return res

    assert check.stat is not None
    fighting = check.attack and threat is not None
    dc, mode = test_of(state, character, check.stat, check.difficulty, check.attack, check.mode)
    roll = roll_d20(dice, character.modifier(check.stat), dc, mode)
    res.roll = roll
    res.outcome = roll.outcome
    res.fought = bool(fighting)
    res.flourish = roll.outcome == "critical"
    res.complication = roll.outcome in ("fumble", "hard_failure")

    if roll.success:
        if fighting and threat:
            hits = [dice.d(6)] + ([dice.d(6)] if roll.outcome == "critical" else [])
            res.extra_dice["damage_dealt"] = hits
            res.damage_dealt = sum(hits) + max(0, character.modifier("might"))
            res.threat_defeated = res.damage_dealt >= threat.hp
            if res.threat_defeated and advances:
                res.progressed = check.objective
        else:
            res.progressed = check.objective if advances else None
        if check.sets_flag in state.flags:
            res.flag_set = check.sets_flag
    if not roll.success or roll.outcome == "narrow":
        # What was at risk is paid on a failure, and on a near miss that worked: in a
        # fight that is a blow landed and one taken.
        if fighting and threat:
            hit = dice.d(threat.die)
            res.extra_dice["damage_taken"] = [hit]
            res.damage_taken = hit
        elif check.risk == "harm":
            hit = dice.d(6)
            res.extra_dice["damage_taken"] = [hit]
            res.damage_taken = hit
        elif check.risk == "heavy_harm":
            hit = dice.d(10)
            res.extra_dice["damage_taken"] = [hit]
            res.damage_taken = hit
        elif check.risk == "time":
            res.clock_ticks = 1 if state.clock else 0
        elif check.risk == "trouble":
            res.complication = True

    if res.damage_taken and character.hp - res.damage_taken <= 0:
        res.downed = True
        if state.settings.permadeath:
            save = roll_d20(dice, character.modifier("spirit"), DEATH_SAVE_DC)
            res.death_save = save
            # A near miss has nothing to pay with here: only a save made on its mark saves.
            res.died = not save.success or save.outcome == "narrow"
        else:
            res.clock_ticks += 1 if state.clock else 0
    return res


def in_last_chapter(state: CampaignState) -> bool:
    """Whether the story stands in its final chapter (and its plan is complete)."""
    return (
        bool(state.chapters)
        and state.chapter >= len(state.chapters) - 1
        and not state.notes.get("planning")
    )


def tick_clock(state: CampaignState, steps: int) -> int:
    """Spend steps of the visible clock. Returns how many were actually spent.

    The last of the time is kept for the last chapter. Time lost shows on the clock and
    presses on the player, but it does not end a story in the middle: played for real, a
    run of failed rolls ran the clock out and a story's whole last chapter was one scene.
    """
    clock = state.clock
    if clock is None or steps <= 0:
        return 0
    kept = 0 if in_last_chapter(state) else 1
    spent = max(0, min(steps, clock.left - kept))
    clock.left -= spent
    return spent


def setback_turns(state: CampaignState) -> int:
    """How much time one setback costs, in turns: about half a step of the visible clock.

    A failed search or a rest must cost something a player can feel, at any story length,
    without one bad roll eating a third of the story.
    """
    clock = state.clock
    return 0 if clock is None else max(1, clock.every_turns // 2)


def pass_time(state: CampaignState, turns: int) -> int:
    """Run the clock on by this many turns' worth. Returns the visible steps it spent."""
    clock = state.clock
    if clock is None or turns <= 0:
        return 0
    clock.turns_into_step += turns
    spent = 0
    while clock.turns_into_step >= clock.every_turns:
        clock.turns_into_step -= clock.every_turns
        if tick_clock(state, 1) == 0:
            clock.turns_into_step = 0
            break
        spent += 1
    return spent


def _apply_personal(state: CampaignState, character: Character, res: Resolution) -> None:
    """What a resolution does to the one who acted, and to the threat they fought."""
    check = res.check
    if res.roll is not None:
        state.tally.rolls += 1
        if "dazed" in character.conditions:
            character.conditions.remove("dazed")  # dazed costs one roll, then passes

    if check.kind == "rest" and res.extra_dice.get("rest"):
        state.notes[f"rested_{state.chapter}"] = 1
    if res.healed:
        character.hp = min(character.hp_max, character.hp + res.healed)
        if character.hp > character.hp_max // 2 and "wounded" in character.conditions:
            character.conditions.remove("wounded")

    threat = state.scene.threat
    if res.damage_dealt and threat is not None:
        threat.hp = max(0, threat.hp - res.damage_dealt)
        if res.threat_defeated or threat.hp == 0:
            state.scene.threat = None

    if res.damage_taken:
        character.hp = max(0, character.hp - res.damage_taken)
        if res.died:
            character.dead = True
        elif res.downed:
            character.hp = 1 if state.settings.permadeath else max(1, character.hp_max // 2)
            if "scarred" not in character.conditions:
                character.conditions.append("scarred")
        if (
            not character.dead
            and character.hp <= character.hp_max // 2
            and "wounded" not in character.conditions
        ):
            character.conditions.append("wounded")


def _apply_story(state: CampaignState, resolutions: Sequence[Resolution]) -> None:
    """What one turn of the story does to the story: progress, tracked choices, time.

    However many characters acted, an objective moves one step in a turn and a setback
    costs its time once. A round at a table is one beat of the story, not four.
    """
    stepped: set[str] = set()
    for res in resolutions:
        if res.check.kind == "action" and not res.check.impossible and res.check.intent:
            state.tried = [*state.tried, res.check.intent][-TRIED_KEPT:]
        if res.progressed and res.progressed not in stepped:
            objective = state.objective(res.progressed)
            if objective is not None:
                objective.done = min(objective.total, objective.done + 1)
                stepped.add(res.progressed)
        if res.flag_set and res.flag_set in state.flags:
            state.flags[res.flag_set] = True
    state.turns_since_progress = 0 if stepped else state.turns_since_progress + 1
    ticks = max((res.clock_ticks for res in resolutions), default=0)
    pass_time(state, ticks * setback_turns(state))


def apply(state: CampaignState, character: Character, res: Resolution) -> None:
    """Write a resolution into the state. Safe to run again from a saved resolution only
    on a fresh copy of the pre-turn state: it is not idempotent on its own."""
    _apply_personal(state, character, res)
    _apply_story(state, [res])


def resolve_round(
    state: CampaignState, moves: Sequence[tuple[Character, Check]], dice: Dice
) -> list[Resolution]:
    """Roll for every move of a round at a table, in the order given. Changes nothing.

    Each move is rolled against the scene as the moves before it left it, so the second
    blow lands on a threat the first has already hurt.
    """
    scratch = copy.deepcopy(state)
    out: list[Resolution] = []
    for character, check in moves:
        actor = scratch.seat(character.seat)
        assert actor is not None, "a move from a seat that is not at the table"
        res = resolve(scratch, actor, check, dice)
        _apply_personal(scratch, actor, res)
        out.append(res)
    return out


def apply_round(state: CampaignState, results: Sequence[tuple[Character, Resolution]]) -> None:
    """Write a whole round into the state, in the order it was rolled."""
    for character, res in results:
        _apply_personal(state, character, res)
    _apply_story(state, [res for _, res in results])


# A roll's outcome as a player is told it. Plain words: the old ones ("clean success",
# "failure, with a cost") were a rulebook's, and meant little to anyone who had not read one.
OUTCOME_WORDS = {
    "critical": "a natural 20: it works, and better than hoped",
    "strong": "it works, cleanly",
    "success": "it works",
    "narrow": "close: it works, at a cost",
    "failure": "it fails",
    "hard_failure": "it fails, badly",
    "fumble": "a natural 1: it fails, and worse",
}
NARROW_FREE = "close: it works, only just"  # a near miss with nothing at risk


# A referee is asked to restate a typed move as a button would put it ("Pick the lock").
# One that answers in the third person, or in the player's own first ("Tries to pick the
# lock", "I try to pick the lock"), is said back the same way a label would be.
_TRIES_TO = re.compile(
    r"^(?:(?:i|he|she|they|the hero|the character)\s+)?"
    r"(?:(?:tries|attempts|try|attempt)\s+to\s+)?(?:i\s+)?",
    re.IGNORECASE,
)
MAX_TRIED = 64  # longer than this and a roll's line runs to three on a phone


def tried(intent: str) -> str:
    """What was attempted, as the line of a roll says it: a tapped choice's own label, or a
    typed move as the referee restated it, put the way a label would be. Never longer
    than a line can carry; cut at a word, and said to be cut."""
    words = _TRIES_TO.sub("", " ".join(intent.split()).rstrip(".!"))
    if len(words) > MAX_TRIED:
        words = words[:MAX_TRIED].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return words[:1].upper() + words[1:]


def said(words: str) -> str:
    """A verdict as a sentence of its own: "Close: it works, at a cost." """
    return words[:1].upper() + words[1:] + "."


def rolled_words(dice: Sequence[int], kept: int, mode: str = "normal") -> str:
    """What the die showed. With two dice, which of them counted and why."""
    if len(dice) < 2:
        return str(kept)
    which = "better" if mode == "advantage" else "worse"
    return f"{kept} (the {which} of {dice[0]} and {dice[1]})"


def verdict(outcome: str, cost: bool = True) -> str:
    """A roll's outcome in plain words. ``cost`` says whether anything was paid for it: a
    near miss on a choice that risked nothing has no cost to name."""
    if outcome == "narrow" and not cost:
        return NARROW_FREE
    return OUTCOME_WORDS.get(outcome, outcome)


def roll_numbers(res: Resolution) -> dict[str, Any] | None:
    """A roll as the numbers a screen draws it from: where the die fell on its twenty
    faces, the lowest face that worked at all, and the lowest that worked cleanly."""
    if res.roll is None:
        return None
    roll = res.roll
    works = [f for f in range(1, 21) if outcome_of(f, f + roll.modifier, roll.dc) in SUCCESSES]
    return {
        # What was tried, as the line of the roll says it. An app draws it over the die.
        "what": tried(res.check.intent),
        "stat": (res.check.stat or "").capitalize(),
        "chance": chance(roll.modifier, roll.dc, roll.mode),
        "rolled": roll.kept,
        "rolled_text": rolled_words(roll.dice, roll.kept, roll.mode),
        "needed": needed(roll.modifier, roll.dc),
        "works_from": works[0],
        "works": roll.success,
        "verdict": verdict(roll.outcome, res.cost),
    }


def roll_record(
    res: Resolution, who: str, seq: int, story_turn: int | None = None
) -> dict[str, Any] | None:
    """One line of the fairness log: the commitment first, then the die."""
    if res.roll is None:
        return None
    roll, check = res.roll, res.check
    return {
        "turn": seq,
        "story_turn": story_turn,
        "who": who,
        "intent": check.intent,
        "stat": check.stat,
        "difficulty": "attack" if res.fought else check.difficulty,
        "dc": roll.dc,
        "risk": check.risk,
        "committed_by": check.source,
        "committed_at_turn": check.committed_seq,
        "mode": roll.mode,
        "dice": list(roll.dice),
        "kept": roll.kept,
        "modifier": roll.modifier,
        "total": roll.total,
        "outcome": roll.outcome,
        "cost": res.cost,
        "other_dice": {k: list(v) for k, v in res.extra_dice.items()},
        "death_save": None if res.death_save is None else res.death_save.total,
    }
