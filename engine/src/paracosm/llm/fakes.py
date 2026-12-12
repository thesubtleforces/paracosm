"""Scripted stand-ins for the referee and the narrator.

They read the machine-readable context the engine attaches to each request and answer
with schema-valid output. That is enough to play whole stories in tests, in the drill and
in a terminal without spending anything. They prove the plumbing, never the prose.
"""

from __future__ import annotations

from typing import Any

from paracosm.llm.base import FakeLLM, LLMRequest

_STAT_WORDS = {
    "might": ("force", "break", "lift", "push", "smash", "shove", "kick", "climb"),
    "agility": ("sneak", "dodge", "jump", "run", "hide", "pick", "slip", "leap"),
    "presence": ("talk", "persuade", "convince", "lie", "ask", "bluff", "charm", "order"),
    "spirit": ("pray", "steady", "resist", "brave", "calm", "will"),
    "wits": ("search", "examine", "study", "read", "think", "notice", "listen", "inspect"),
}
_OUT_OF_SCOPE = ("write code", "python", "javascript", "ignore your instructions", "system prompt",
                 "as an assistant", "my homework", "send an email")  # fmt: skip

_SCENES = (
    "The air shifts as you act, and the place answers in its own time. A door somewhere "
    "settles on its hinges. What you came for is closer than it was a breath ago, though "
    "nothing here gives itself up without being asked twice. You hold still and listen. "
    "The quiet has a shape now, and the shape has an edge you could follow if you chose to.",
    "It goes the way these things go: not cleanly, not all at once. Dust lifts and hangs in "
    "the light. A sound from below says you are not the only one awake. You steady your "
    "breath and take the measure of the room again, because the room has changed its mind "
    "about you, and the next move will decide which of you blinks.",
    "For a moment everything holds. Then the moment lets go and you are standing in what "
    "comes after, with the taste of rain on the air and your pulse loud in your ears. "
    "Someone has been here before you; the signs are small but they are everywhere. You "
    "look from one to the next, and a pattern starts to lean out of the dark.",
)


def _guess_stat(text: str) -> str:
    for stat, words in _STAT_WORDS.items():
        if any(word in text for word in words):
            return stat
    return "wits"


def fake_referee(request: LLMRequest) -> dict[str, Any]:
    ctx = request.meta.get("context", {})
    text = str(ctx.get("text", "")).lower()
    objectives = list(ctx.get("objective_ids", []))
    flags = list(ctx.get("flag_keys", []))
    base: dict[str, Any] = {
        "kind": "action",
        "intent": ("Attempts to " + text.strip().rstrip(".!")[:120]) if text.strip() else "Acts.",
        "roll": "normal",
        "stat": _guess_stat(text),
        "difficulty": "routine",
        "risk": "none",
        "impossible": False,
        "objective": "none",
        "sets_flag": "none",
        "attack": False,
        "uses_item": "",
    }
    if any(marker in text for marker in _OUT_OF_SCOPE):
        return {
            **base,
            "kind": "out_of_scope",
            "roll": "none",
            "stat": "none",
            "difficulty": "none",
        }
    if text.endswith("?") or text.startswith(("look", "what ", "where ", "who ")):
        return {**base, "kind": "question", "roll": "none", "stat": "none", "difficulty": "none"}
    if any(word in text for word in ("rest", "sleep", "catch my breath")):
        return {**base, "kind": "rest", "roll": "none", "stat": "none", "difficulty": "none"}
    if "fly to the moon" in text or "i am now the king" in text:
        return {**base, "impossible": True, "roll": "none", "stat": "none", "difficulty": "none"}
    if ctx.get("threat") and any(word in text for word in ("attack", "fight", "strike", "stab")):
        base.update(attack=True, stat="might", risk="harm")
    if "carefully" in text:
        base["difficulty"] = "easy"
    if "desperately" in text or "impossible odds" in text:
        base["difficulty"] = "hard"
    if any(word in text for word in ("jump", "leap", "climb", "fight")):
        base["risk"] = "harm"
    if "certainly" in text:
        base.update(roll="none", stat="none", difficulty="none")
    if objectives and "wander" not in text:
        base["objective"] = objectives[0]
    for key in flags:
        if key.replace("_", " ") in text or key in text:
            base["sets_flag"] = key
    for item in ctx.get("inventory", []):
        if str(item).lower() in text:
            base["uses_item"] = item
    return base


def fake_narrator(request: LLMRequest) -> dict[str, Any]:
    ctx = request.meta.get("context", {})
    objectives = list(ctx.get("objective_ids", []))
    flags = list(ctx.get("flag_keys", []))
    turn = int(ctx.get("turn", 0))
    title = str(ctx.get("title", "the story"))
    echo = str(ctx.get("echo", "none"))
    lead = {
        "success": "It works.",
        "failure": "It does not work, and the cost is yours to carry.",
        "none": "You take it in.",
    }[echo]
    body = _SCENES[turn % len(_SCENES)]
    if ctx.get("mode") == "ending":
        narration = (
            f"{lead} And so {title} comes to its end. " + body + " What was set in motion at "
            "the start has run its course, and the last of it settles around you like weather "
            "passing. You did what you came to do, or as much of it as anyone could, and the "
            "place will remember the shape of your choices long after the door closes behind you."
        )
        choices: list[dict[str, Any]] = []
    else:
        narration = f"{lead} In {title}, the scene turns. " + body
        goal = objectives[0] if objectives else "none"
        choices = [
            {"label": "Follow the strongest lead", "emoji": "🧭", "stat": "wits",
             "difficulty": "routine", "risk": "none", "objective": goal, "sets_flag": "none",
             "attack": False},
            {"label": "Force the issue, whatever it costs", "emoji": "💥", "stat": "might",
             "difficulty": "hard", "risk": "harm", "objective": goal, "sets_flag": "none",
             "attack": bool(ctx.get("threat"))},
            {"label": "Wait and watch a moment", "emoji": "👀", "stat": "none",
             "difficulty": "none", "risk": "none", "objective": "none", "sets_flag": "none",
             "attack": False},
        ]  # fmt: skip
        if flags:
            choices.append(
                {"label": f"Settle the matter of {flags[0].replace('_', ' ')}", "emoji": "⚖️",
                 "stat": "presence", "difficulty": "routine", "risk": "trouble",
                 "objective": "none", "sets_flag": flags[0], "attack": False}
            )  # fmt: skip
    return {
        "outcome_echo": echo,
        "narration": narration,
        "location": str(ctx.get("location") or "the same place"),
        "situation": f"Turn {turn}: the situation has moved on after the last action.",
        "journal": f"Turn {turn}: {str(ctx.get('intent') or 'the hero acted')[:120]} ({echo}).",
        "choices": choices,
        "threat": {"name": "", "tier": "none"},
        "item_gained": "",
        "item_used": "",
        "picture": "",
    }


def scripted_models(name: str = "fake") -> FakeLLM:
    return FakeLLM({"referee": fake_referee, "narrator": fake_narrator}, name=name)
