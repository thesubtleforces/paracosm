"""The narrator: write the scene for an outcome that code has already decided.

The request tells the model what happened. The answer is checked here before anyone sees
it: it must fit the schema, repeat the outcome it was given, stay inside the length, leak
nothing hidden and show no machinery. Small faults are repaired in code (a long scene is
cut at a sentence end; a missing goal-advancing choice is added from the story plan).
Anything else is refused, and the engine falls back or asks the player to tap again.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from paracosm.game.mechanics import OUTCOME_WORDS, Resolution, make_threat
from paracosm.game.models import (
    DIFFICULTIES,
    DIFFICULTY_LABEL,
    MAX_INVENTORY,
    MAX_ITEM_NAME,
    RISKS,
    STAT_EMOJI,
    STATS,
    THREAT_TIERS,
    CampaignState,
    Character,
    PendingChoice,
    Threat,
)
from paracosm.game.pacing import chapter_count
from paracosm.game.referee import describe_character, open_flags
from paracosm.game.saga import notes as saga_notes
from paracosm.game.spine import Spine
from paracosm.game.text import (
    clean_prose,
    count_words,
    leak_in,
    one_emoji,
    open_ending,
    plumbing_in,
    shorten,
    truncate_words,
)
from paracosm.llm.base import LLMRequest, SystemBlock
from paracosm.paths import PROMPTS_DIR
from paracosm.schema import SchemaError, validate

WORDS_TARGET = (60, 90)
WORDS_MAX = 110
WORDS_MIN = 20
ENDING_WORDS_MAX = 170
# A round at a table has several characters to give a beat to, so it runs longer.
PARTY_WORDS_TARGET = (80, 130)
PARTY_WORDS_MAX = 170
PARTY_ENDING_WORDS_MAX = 230
MAX_CHOICES = 4
MIN_CHOICES = 2
MAX_LABEL = 60
DEFAULT_EMOJI = "✨"


class SceneInvalid(ValueError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


@dataclass
class SceneDraft:
    narration: str
    location: str
    situation: str
    journal: str
    choices: list[PendingChoice]
    threat: Threat | None = None
    item_gained: str | None = None
    item_used: str | None = None
    picture: str = ""
    repairs: list[str] = field(default_factory=list)
    item_seat: str | None = None  # at a table: whose pack the items are about


# One character's move in a round at a table, and what the dice made of it.
Acted = tuple[Character, Resolution]


def narrator_schema(
    objective_ids: Sequence[str],
    flag_keys: Sequence[str],
    actors: Sequence[str] | None = None,
) -> dict[str, Any]:
    """The shape of a scene. ``actors`` are the characters who moved in a round at a table:
    the narrator then repeats back one outcome for each of them, not one for the turn."""
    choice = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "label",
            "emoji",
            "stat",
            "difficulty",
            "risk",
            "objective",
            "sets_flag",
            "attack",
        ],  # fmt: skip
        "properties": {
            "label": {"type": "string", "maxLength": 400},
            "emoji": {"type": "string", "maxLength": 16},
            "stat": {"type": "string", "enum": [*STATS, "none"]},
            "difficulty": {"type": "string", "enum": [*DIFFICULTIES, "none"]},
            "risk": {"type": "string", "enum": list(RISKS)},
            "objective": {"type": "string", "enum": [*objective_ids, "none"]},
            "sets_flag": {"type": "string", "enum": [*flag_keys, "none"]},
            "attack": {"type": "boolean"},
        },
    }
    properties: dict[str, Any] = {
        "outcome_echo": {"type": "string", "enum": ["success", "failure", "none"]},
        "narration": {"type": "string", "maxLength": 6000},
        "location": {"type": "string", "maxLength": 400},
        "situation": {"type": "string", "maxLength": 1200},
        "journal": {"type": "string", "maxLength": 1200},
        "choices": {"type": "array", "maxItems": 8, "items": choice},
        "threat": {
            "type": "object",
            "additionalProperties": False,
            "required": ["name", "tier"],
            "properties": {
                "name": {"type": "string", "maxLength": 400},
                "tier": {"type": "string", "enum": ["none", *THREAT_TIERS]},
            },
        },
        "item_gained": {"type": "string", "maxLength": 400},
        "item_used": {"type": "string", "maxLength": 400},
        "picture": {"type": "string", "maxLength": 1200},
    }
    required = list(properties)
    if actors is not None:
        del properties["outcome_echo"]
        outcomes = {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["who", "result"],
                "properties": {
                    "who": {"type": "string", "enum": list(actors)},
                    "result": {"type": "string", "enum": ["success", "failure", "none"]},
                },
            },
        }
        properties = {
            "outcomes": outcomes,
            **properties,
            "item_who": {"type": "string", "enum": [*actors, "none"]},
        }
        required = list(properties)
    return {
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": properties,
    }


def narrator_doctrine() -> SystemBlock:
    return SystemBlock((PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8"), cache=True)


def campaign_block(state: CampaignState, spine: Spine | None) -> SystemBlock:
    """What stays true for the whole campaign: cached after the doctrine."""
    lines = [
        "THIS CAMPAIGN",
        f"Title: {state.title}",
        f"Tone: {state.tone or 'adventurous'}",
        f"Rating: {state.settings.rating}",
        f"Goal: {state.goal}",
    ]
    if state.stakes:
        lines.append(f"Stakes: {state.stakes}")
    if state.saga is not None:
        lines.extend(["", *saga_notes(state.saga)])
    lines.append("")
    lines.append("CAST")
    for seat in state.seats:
        lines.append(f"- {seat.name}" + (f", {seat.concept}" if seat.concept else ""))
    if spine is not None:
        lines.extend(["", "HIDDEN NOTES (never reveal; steer by them)"])
        if spine.truth:
            lines.append(f"The truth: {spine.truth}")
        for index, chapter in enumerate(spine.chapters):
            lines.append(f"Chapter {index + 1}, {chapter.title}: {chapter.premise}")
            if index != state.chapter:
                continue  # the detail of other chapters would only tempt a spoiler
            for objective in chapter.objectives:
                if objective.hidden:
                    lines.append(f"  - {objective.id}: {objective.hidden}")
        if spine.finale:
            lines.append(f"Finale: {spine.finale}")
        if spine.flags:
            lines.append(
                "Tracked choices: " + "; ".join(f"{f.key} = {f.meaning}" for f in spine.flags)
            )
    return SystemBlock("\n".join(lines), cache=True)


def describe_outcome(
    res: Resolution, character: Character, state: CampaignState, *, shared: bool = True
) -> list[str]:
    """Plain statements of what the dice decided, for the narrator to dramatise.

    ``shared`` is False for one character among several in a round: what the round did to
    the story as a whole (progress, lost time) is then said once, for all of them.
    """
    check = res.check
    lines = [f"Action: {check.intent or 'the chosen option'}"]
    if check.kind == "question":
        lines.append("This is a question or a look around: answer it in the scene. No time passes.")
    elif check.kind == "rest":
        lines.append(
            f"The character rests and recovers {res.healed} HP." if res.healed
            else "The character rests, but gains nothing more from resting here."
        )  # fmt: skip
    elif check.impossible:
        lines.append(
            "This cannot happen in this world. Narrate the attempt coming to nothing, "
            "harmlessly, and turn the scene back to what is possible."
        )
    elif res.roll is None:
        lines.append("Outcome: it simply works (no test was needed).")
    else:
        words = {
            "critical": "success, with a flourish (one extra touch in their favour)",
            "strong": "a clean success",
            "success": "success",
            "failure": "failure",
            "hard_failure": "failure, and a complication arises",
            "fumble": "failure, with a complication (never slapstick unless the tone allows)",
        }
        lines.append(f"Outcome: {words[res.outcome]}.")
    if res.damage_dealt:
        threat = state.scene.threat
        name = threat.name if threat else "the threat"
        lines.append(
            f"{name} is defeated."
            if res.threat_defeated
            else f"{name} is hurt but still dangerous."
        )
    if res.damage_taken:
        if res.died:
            lines.append(
                f"{character.name} takes a mortal blow and dies. Give the death its weight."
            )
        elif res.downed:
            lines.append(
                f"{character.name} is struck down and blacks out. Cut to them coming round: "
                "alive, marked by it, and having lost time or ground."
            )
        else:
            lines.append(
                f"{character.name} is hurt ({res.damage_taken} harm; the engine tracks it)."
            )
    if res.complication and not res.damage_taken:
        lines.append("A complication: a new problem enters the scene.")
    if res.roll is not None and not res.success and not res.damage_taken:
        # The sheet and the story must agree: a wound the engine did not deal is not real.
        lines.append(f"{character.name} is not hurt by this: do not describe an injury.")
    if not shared:
        if res.flag_set:
            lines.append(f"Settled: {res.flag_set}.")
        return lines
    if res.clock_ticks:
        lines.append("Time is lost: this cost them precious time.")
    if res.progressed:
        objective = next(
            (o for c in state.chapters for o in c.objectives if o.id == res.progressed), None
        )
        if objective is not None:
            lines.append(
                f"Progress: '{objective.label}' is now {objective.done} of {objective.total}. "
                "Show the step that earned it."
            )
    if res.flag_set:
        lines.append(f"Settled: {res.flag_set}.")
    return lines


def in_last_chapter(state: CampaignState) -> bool:
    """Whether the story stands in its final chapter (and its plan is complete)."""
    return (
        bool(state.chapters)
        and state.chapter >= len(state.chapters) - 1
        and not state.notes.get("planning")
    )


def narrator_request(
    state: CampaignState,
    spine: Spine | None,
    character: Character,
    res: Resolution,
    directives: Sequence[str],
    *,
    mode: str = "scene",
    budget: str,
    timeout_s: float,
    meta: Mapping[str, Any],
) -> LLMRequest:
    """Build the narrator call. ``state`` is the state after the dice were applied."""
    objectives = state.open_objectives()
    flags = open_flags(state)
    chapter = state.current_chapter()
    threat = state.scene.threat
    parts: list[str] = []
    if mode == "ending":
        parts.extend(["THIS IS THE FINAL SCENE: THE STORY ENDS HERE.", ""])
    if chapter is not None:
        parts.append(f'CHAPTER {state.chapter + 1} of {chapter_count(state)}: "{chapter.title}"')
    parts.append("OPEN OBJECTIVES")
    parts.extend(f"- {o.id}: {o.label} ({o.done} of {o.total})" for o in objectives)
    if not objectives:
        parts.append("- none")
    if state.clock is not None:
        parts.append(f"CLOCK: {state.clock.left} {state.clock.unit} to {state.clock.until}")
    if flags and spine is not None:
        parts.append("OPEN FLAGS: " + "; ".join(f"{k} ({spine.flag_meaning(k)})" for k in flags))
        if in_last_chapter(state) and mode != "ending":
            parts.append(
                "This is the last chapter. Offer one choice for each open flag, marked with "
                "sets_flag, so that the player can settle it now."
            )
    if mode == "ending" and spine is not None and spine.flags:
        parts.append("TRACKED CHOICES, AS THEY STAND")
        parts.extend(
            f"- {f.key}: {'yes' if state.flags.get(f.key) else 'no'} ({f.meaning})"
            for f in spine.flags
        )
    parts.extend(["", "STORY SO FAR", state.recap or "The story is just beginning."])
    parts.extend(
        [
            "",
            "SCENE BEFORE THIS ACTION",
            f"Location: {state.scene.location or 'unknown'}",
            f"Situation: {state.scene.summary or 'the opening'}",
            f"Threat present: {threat.name} ({threat.tier})" if threat else "Threat present: none",
            "",
            "CHARACTER",
            describe_character(character),
            "",
            "WHAT JUST HAPPENED (decided by the engine; do not change it)",
            *describe_outcome(res, character, state),
        ]
    )
    if directives:
        parts.extend(["", "DIRECTION", *[f"- {d}" for d in directives]])
    if mode == "ending":
        parts.extend(
            [
                "",
                "Write the ending now, in 90 to 150 words, in three movements:",
                "1. One or two sentences: the result of the last action above.",
                "2. What follows, through to the close the DIRECTION describes. Time may pass. "
                "Leave no doubt whether the goal was achieved: show it in the story's own "
                "terms, never announce it.",
                "3. A last image. The story is over, and nothing is left for the hero to decide.",
                "Stay true to the story so far: where the ending you were given clashes with "
                "something that happened, keep what happened. No cliffhanger, no question, no "
                "new danger, no invitation to choose. Return an empty list of choices.",
                f'outcome_echo must be "{res.echo}".',
            ]
        )
    else:
        parts.extend(["", f'Write the next scene. outcome_echo must be "{res.echo}".'])
    context = {
        "mode": mode,
        "echo": res.echo,
        "objective_ids": [o.id for o in objectives],
        "flag_keys": flags,
        "threat": bool(threat),
        "title": state.title,
        "location": state.scene.location,
        "turn": state.turn,
        "progressed": res.progressed,
        "intent": res.check.intent,
    }
    return LLMRequest(
        role="narrator",
        system=(narrator_doctrine(), campaign_block(state, spine)),
        user="\n".join(parts),
        schema=narrator_schema([o.id for o in objectives], flags),
        schema_name="scene",
        # Real scenes run to about 450 tokens and endings to 600. A scene that hits the
        # ceiling is lost and sent to the fallback model, so the ceiling is generous.
        max_tokens=1300 if mode == "ending" else 1000,
        timeout_s=timeout_s,
        budget=budget,
        meta={**meta, "context": context},
    )


def describe_round(
    acted: Sequence[Acted],
    state: CampaignState,
    *,
    held: Sequence[Character] = (),
    arrived: Sequence[Character] = (),
) -> list[str]:
    """What a whole round decided, character by character, then for the story."""
    lines: list[str] = []
    for index, (character, res) in enumerate(acted, start=1):
        # The word to repeat back is spelled out: "it simply works" is "none", not "success".
        lines.append(f"{index}. {character.name} [result: {res.echo}]")
        lines.extend(f"   {line}" for line in describe_outcome(res, character, state, shared=False))
    for character in held:
        lines.append(
            f"{character.name} did not act this round: they hang back and keep watch. "
            "Nothing happens to them."
        )
    for character in arrived:
        lines.append(
            f"{character.name} has only now joined the others: bring them into the scene "
            "with a reason to be there."
        )
    earned: dict[str, list[str]] = {}
    for character, res in acted:
        if res.progressed:
            earned.setdefault(res.progressed, []).append(character.name)
    for objective_id, names in earned.items():
        objective = next(
            (o for c in state.chapters for o in c.objectives if o.id == objective_id), None
        )
        if objective is not None:
            lines.append(
                f"Progress this round: '{objective.label}' is now {objective.done} of "
                f"{objective.total}, earned by {' and '.join(names)}. Show the step that earned it."
            )
    if any(res.clock_ticks for _, res in acted):
        lines.append("Time is lost: this round cost them precious time.")
    return lines


def party_request(
    state: CampaignState,
    spine: Spine | None,
    acted: Sequence[Acted],
    directives: Sequence[str],
    *,
    held: Sequence[Character] = (),
    arrived: Sequence[Character] = (),
    mode: str = "scene",
    budget: str,
    timeout_s: float,
    meta: Mapping[str, Any],
) -> LLMRequest:
    """Build the narrator call for a round at a table: several characters, one scene.

    ``state`` is the state after the round's dice were applied.
    """
    objectives = state.open_objectives()
    flags = open_flags(state)
    chapter = state.current_chapter()
    threat = state.scene.threat
    names = [character.name for character, _ in acted]
    parts: list[str] = []
    if mode == "ending":
        parts.extend(["THIS IS THE FINAL SCENE: THE STORY ENDS HERE.", ""])
    if chapter is not None:
        parts.append(f'CHAPTER {state.chapter + 1} of {chapter_count(state)}: "{chapter.title}"')
    parts.append("OPEN OBJECTIVES")
    parts.extend(f"- {o.id}: {o.label} ({o.done} of {o.total})" for o in objectives)
    if not objectives:
        parts.append("- none")
    if state.clock is not None:
        parts.append(f"CLOCK: {state.clock.left} {state.clock.unit} to {state.clock.until}")
    if flags and spine is not None:
        parts.append("OPEN FLAGS: " + "; ".join(f"{k} ({spine.flag_meaning(k)})" for k in flags))
        if in_last_chapter(state) and mode != "ending":
            parts.append(
                "This is the last chapter. Offer one choice for each open flag, marked with "
                "sets_flag, so that the table can settle it now."
            )
    if mode == "ending" and spine is not None and spine.flags:
        parts.append("TRACKED CHOICES, AS THEY STAND")
        parts.extend(
            f"- {f.key}: {'yes' if state.flags.get(f.key) else 'no'} ({f.meaning})"
            for f in spine.flags
        )
    parts.extend(["", "STORY SO FAR", state.recap or "The story is just beginning."])
    parts.extend(
        [
            "",
            "SCENE BEFORE THIS ROUND",
            f"Location: {state.scene.location or 'unknown'}",
            f"Situation: {state.scene.summary or 'the opening'}",
            f"Threat present: {threat.name} ({threat.tier})" if threat else "Threat present: none",
            "",
            "THE PARTY (several players share this scene: write in the third person and call "
            'each character by name; never "you")',
        ]
    )
    for character in state.players():
        sheet = describe_character(character).split("\n")
        parts.extend(f"  {line}" if i else f"- {line}" for i, line in enumerate(sheet))
    parts.extend(
        [
            "",
            "WHAT JUST HAPPENED THIS ROUND (decided by the engine; do not change any of it)",
            *describe_round(acted, state, held=held, arrived=arrived),
        ]
    )
    if directives:
        parts.extend(["", "DIRECTION", *[f"- {d}" for d in directives]])
    listed = ", ".join(names)
    if mode == "ending":
        parts.extend(
            [
                "",
                "Write the ending now, in 120 to 190 words, in three movements:",
                "1. Briefly, the result of each action above, in that order.",
                "2. What follows, through to the close the DIRECTION describes. Time may pass. "
                "Leave no doubt whether the goal was achieved: show it in the story's own "
                "terms, never announce it.",
                "3. A last image that has the whole party in it. The story is over, and nothing "
                "is left for anyone to decide.",
                "Stay true to the story so far: where the ending you were given clashes with "
                "something that happened, keep what happened. No cliffhanger, no question, no "
                "new danger, no invitation to choose. Return an empty list of choices.",
            ]
        )
    else:
        parts.extend(
            [
                "",
                f"Write the next scene for the whole table, in {PARTY_WORDS_TARGET[0]} to "
                f"{PARTY_WORDS_TARGET[1]} words. Give each character who acted one clear beat, "
                "in the order above and true to their outcome. End on a moment that asks the "
                "party for a decision, and offer choices that suit different characters.",
            ]
        )
    parts.append(
        f'In "outcomes", list each of {listed} once, with the result shown in brackets after '
        "their name above."
    )
    context = {
        "mode": mode,
        "party": True,
        "actors": [{"name": c.name, "echo": res.echo} for c, res in acted],
        "objective_ids": [o.id for o in objectives],
        "flag_keys": flags,
        "threat": bool(threat),
        "title": state.title,
        "location": state.scene.location,
        "turn": state.turn,
        "intent": "; ".join(f"{c.name}: {res.check.intent}" for c, res in acted),
    }
    return LLMRequest(
        role="narrator",
        system=(narrator_doctrine(), campaign_block(state, spine)),
        user="\n".join(parts),
        schema=narrator_schema([o.id for o in objectives], flags, actors=names),
        schema_name="scene",
        max_tokens=1700 if mode == "ending" else 1400,
        timeout_s=timeout_s,
        budget=budget,
        meta={**meta, "context": context},
    )


def _clean_choice(raw: Mapping[str, Any], key: str, objectives: set[str], flags: set[str],
                  threat_present: bool) -> PendingChoice | None:  # fmt: skip
    label = shorten(clean_prose(str(raw.get("label", ""))), MAX_LABEL)
    if not label:
        return None
    stat = raw.get("stat") if raw.get("stat") in STATS else None
    attack = bool(raw.get("attack")) and threat_present
    if attack and stat not in ("might", "agility"):
        stat = "might"
    difficulty: str | None = None
    risk = "none"
    if stat is not None:
        difficulty = str(raw["difficulty"]) if raw.get("difficulty") in DIFFICULTIES else "routine"
        if difficulty == "legendary":
            difficulty = "heroic"  # a menu never offers the nearly impossible
        risk = str(raw["risk"]) if raw.get("risk") in RISKS else "none"
        if attack and risk == "none":
            risk = "harm"
    objective = raw.get("objective") if raw.get("objective") in objectives else None
    sets_flag = raw.get("sets_flag") if raw.get("sets_flag") in flags else None
    emoji = one_emoji(str(raw.get("emoji", "")), STAT_EMOJI.get(stat or "", DEFAULT_EMOJI))
    return PendingChoice(
        key=key, label=label, emoji=emoji, stat=stat, difficulty=difficulty, risk=risk,
        objective=objective, sets_flag=sets_flag, attack=attack,
    )  # fmt: skip


def validate_scene(
    data: Any,
    *,
    state: CampaignState,
    spine: Spine | None,
    character: Character,
    res: Resolution,
    mode: str = "scene",
    extra_secrets: Sequence[str] = (),
    revealed: Sequence[str] = (),
    lenient: bool = False,
    party: Sequence[Acted] | None = None,
    echo_strict: bool = True,
) -> SceneDraft:
    """Check and bound a narrator answer. ``state`` is the state after the dice.

    ``revealed`` is what code told the narrator to bring on stage this turn (a chapter's
    closing beat, the finale): hidden until now, and no leak once it is asked for.
    ``party`` is given for a round at a table: every character who acted, with their
    outcome. ``character`` and ``res`` are then not read. ``echo_strict`` is turned off for
    a table's round being tried again: the dice line above the scene is the record either
    way, and a table must not be left waiting on a scene that never passes.
    """
    objectives = [o.id for o in state.open_objectives()]
    flags = open_flags(state)
    actors = None if party is None else [c.name for c, _ in party]
    try:
        validate(data, narrator_schema(objectives, flags, actors=actors))
    except SchemaError as exc:
        raise SceneInvalid("schema", str(exc)) from exc
    repairs: list[str] = []
    if party is None:
        if data["outcome_echo"] != res.echo:
            raise SceneInvalid("echo", f"told {res.echo}, wrote {data['outcome_echo']}")
    else:
        told = {c.name: r.echo for c, r in party}
        wrote = {str(o["who"]): str(o["result"]) for o in data["outcomes"]}
        # A success must come back a success and a failure a failure. Where nothing was
        # at stake ("none") there is no outcome to get wrong.
        wrong = sorted(n for n, r in told.items() if r != "none" and wrote.get(n) != r)
        if wrong and echo_strict:
            raise SceneInvalid("echo", "outcome not repeated for " + ", ".join(wrong))
        if wrong:
            repairs.append("echo_ignored")

    narration = clean_prose(data["narration"])
    if party is None:
        limit = ENDING_WORDS_MAX if mode == "ending" else WORDS_MAX
    else:
        limit = PARTY_ENDING_WORDS_MAX if mode == "ending" else PARTY_WORDS_MAX
    narration, cut = truncate_words(narration, limit)
    if cut:
        repairs.append("truncated")
    if count_words(narration) < WORDS_MIN:
        raise SceneInvalid("too_short", f"{count_words(narration)} words")
    if mode == "ending" and not lenient and open_ending(narration):
        # A matter of quality, not safety: worth one more try, never worth failing a turn.
        raise SceneInvalid("open_ending", "the final scene stops on a question or a decision")

    location = shorten(clean_prose(data["location"]), 60)
    situation = shorten(clean_prose(data["situation"]), 240)
    journal = shorten(clean_prose(data["journal"]), 200)
    picture = shorten(clean_prose(data["picture"]), 300)

    asked_for = " ".join(revealed)
    secrets = [
        secret
        for secret in [*(spine.secrets() if spine else []), *extra_secrets]
        if secret not in asked_for
    ]
    shown = [narration, location, *[str(c.get("label", "")) for c in data["choices"]]]
    for text in shown:
        leaked = leak_in(text, secrets)
        if leaked:
            raise SceneInvalid("leak", "a hidden note appears in the scene")
        machinery = plumbing_in(text)
        if machinery:
            raise SceneInvalid("plumbing", machinery)

    # Threat: only a new one, only when none is present, only on a real tier.
    threat: Threat | None = None
    tier = data["threat"]["tier"]
    name = shorten(clean_prose(data["threat"]["name"]), 40)
    if tier in THREAT_TIERS and name and state.scene.threat is None and mode != "ending":
        threat = make_threat(name, tier)
    threat_present = threat is not None or state.scene.threat is not None

    choices: list[PendingChoice] = []
    if mode != "ending":
        seen: set[str] = set()
        for raw in data["choices"]:
            if len(choices) >= MAX_CHOICES:
                repairs.append("extra_choices_dropped")
                break
            choice = _clean_choice(
                raw, str(len(choices) + 1), set(objectives), set(flags), threat_present
            )
            if choice is None or choice.label.lower() in seen:
                continue
            seen.add(choice.label.lower())
            choices.append(choice)
        if objectives and not any(c.objective for c in choices):
            # Every scene offers at least one way toward the goal. If the narrator gave
            # none, one is added from the story plan.
            target = objectives[0]
            plan = spine.objective(target) if spine else None
            label = shorten(plan.lead, MAX_LABEL) if plan and plan.lead else ""
            lead = PendingChoice(
                key="", label=label or "Follow the trail", emoji="🧭", stat="wits",
                difficulty="routine", risk="none", objective=target,
            )  # fmt: skip
            if len(choices) >= MAX_CHOICES:
                choices[-1] = lead
            else:
                choices.append(lead)
            repairs.append("goal_choice_added")
        if spine is not None and in_last_chapter(state):
            # The choices a story tracks decide its ending, so in the last chapter each one
            # still open is always on offer. Taking it is a decision, not a test.
            for flag in flags:
                if any(c.sets_flag == flag for c in choices):
                    continue
                offer = PendingChoice(
                    key="", label=shorten(spine.flag_lead(flag), MAX_LABEL), emoji="⚖️",
                    stat=None, difficulty=None, risk="none", sets_flag=flag,
                )  # fmt: skip
                spare = next(
                    (i for i in reversed(range(len(choices)))
                     if not choices[i].objective and not choices[i].sets_flag),
                    None,
                )  # fmt: skip
                if len(choices) < MAX_CHOICES:
                    choices.append(offer)
                elif spare is not None:
                    choices[spare] = offer
                else:
                    continue
                repairs.append("flag_choice_added")
        for index, choice in enumerate(choices, start=1):
            choice.key = str(index)
        if len(choices) < MIN_CHOICES:
            raise SceneInvalid("too_few_choices", str(len(choices)))

    # Items: at most one gained, and only on a success that was rolled for. At a table
    # the narrator says whose pack it is, and only that character's own roll can earn it.
    owner: Character | None = character
    owner_res: Resolution | None = res
    if party is not None:
        named = next(((c, r) for c, r in party if c.name == data["item_who"]), None)
        owner, owner_res = named if named is not None else (None, None)
    item_gained: str | None = None
    wanted = shorten(clean_prose(data["item_gained"]), MAX_ITEM_NAME)
    if wanted:
        earned = owner_res is not None and owner_res.roll is not None and owner_res.success
        owned = {i.lower() for i in owner.inventory} if owner is not None else set()
        if (
            owner is not None
            and earned
            and wanted.lower() not in owned
            and len(owner.inventory) < MAX_INVENTORY
        ):
            item_gained = wanted
        else:
            repairs.append("item_refused")
    item_used: str | None = None
    used = clean_prose(data["item_used"]).lower()
    if used and owner is not None:
        item_used = next((i for i in owner.inventory if i.lower() == used), None)

    return SceneDraft(
        narration=narration, location=location, situation=situation, journal=journal,
        choices=choices, threat=threat, item_gained=item_gained, item_used=item_used,
        picture=picture, repairs=repairs,
        item_seat=owner.seat if party is not None and owner is not None else None,
    )  # fmt: skip


def dice_line(res: Resolution, shown: bool, who: str = "") -> str:
    """The roll, shown honestly: the die, the modifier, the total and what it was against.

    ``who`` names the character at a table, where several roll in one round.
    """
    if res.roll is None or not shown:
        return ""
    roll, check = res.roll, res.check
    stat = (check.stat or "").capitalize()
    if who:
        stat = f"{who}, {stat}"
    if len(roll.dice) == 2:
        die = f"d20({roll.dice[0]}, {roll.dice[1]} → {roll.kept})"
    else:
        die = f"d20({roll.kept})"
    sign = "+" if roll.modifier >= 0 else "−"
    against = (
        f"Defense {roll.dc}" if res.fought
        else f"{DIFFICULTY_LABEL.get(check.difficulty or '', 'DC')} {roll.dc}"
    )  # fmt: skip
    words = OUTCOME_WORDS[roll.outcome]
    return f"🎲 {stat}: {die} {sign} {abs(roll.modifier)} = {roll.total} vs {against}: {words}"
