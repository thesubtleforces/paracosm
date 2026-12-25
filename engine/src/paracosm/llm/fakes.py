"""Scripted stand-ins for the referee and the narrator.

They read the machine-readable context the engine attaches to each request and answer
with schema-valid output. That is enough to play whole stories in tests, in the drill and
in a terminal without spending anything. They prove the plumbing, never the prose.
"""

from __future__ import annotations

import re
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

# What a player asks about the game itself, in plain words and with no "ooc:" before it.
_ABOUT_THE_GAME = ("how do i play as someone else", "how do i save", "turn the pictures off")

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
        "turns_down": "none",
        "attack": False,
        "uses_item": "",
    }
    if any(marker in text for marker in _ABOUT_THE_GAME):
        return {
            **base,
            "kind": "about_the_game",
            "roll": "none",
            "stat": "none",
            "difficulty": "none",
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
    actors = list(ctx.get("actors") or [])
    lead = {
        "success": "It works.",
        "failure": "It does not work, and the cost is yours to carry.",
        "none": "You take it in.",
    }[echo]
    if actors:
        # A round at a table: one beat for each character who moved, by name.
        beats = {"success": "{name} makes it work.", "failure": "{name} comes off worse.",
                 "none": "{name} takes it in."}  # fmt: skip
        lead = " ".join(beats[str(a["echo"])].format(name=a["name"]) for a in actors)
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
            {"label": "Follow the strongest lead", "kind": "go", "stat": "wits",
             "difficulty": "routine", "risk": "none", "objective": goal, "sets_flag": "none",
             "attack": False},
            {"label": "Force the issue, whatever it costs", "kind": "fight", "stat": "might",
             "difficulty": "hard", "risk": "harm", "objective": goal, "sets_flag": "none",
             "attack": bool(ctx.get("threat"))},
            {"label": "Wait and watch a moment", "kind": "rest", "stat": "none",
             "difficulty": "none", "risk": "none", "objective": "none", "sets_flag": "none",
             "attack": False},
        ]  # fmt: skip
        if flags:
            choices.append(
                {"label": f"Settle the matter of {flags[0].replace('_', ' ')}", "kind": "persuade",
                 "stat": "presence", "difficulty": "routine", "risk": "trouble",
                 "objective": "none", "sets_flag": flags[0], "attack": False}
            )  # fmt: skip
    people: list[dict[str, str]] = []
    stranger = ctx.get("stranger")
    if isinstance(stranger, dict) and stranger.get("name") and ctx.get("mode") != "ending":
        # One of the plan's people walks in and is named, as a real narrator introduces
        # them: one to a scene, until the story has met them all.
        name = str(stranger["name"])
        who = str(stranger.get("role") or "someone new to you")
        narration = f"{name} is here: {who}. {narration}"
        people = [{"name": name, "who": who}]
    location = str(ctx.get("location") or "the same place")
    climbed = echo == "success" or any(str(a.get("echo")) == "success" for a in actors)
    if climbed and "climb to the lamp room" in str(ctx.get("intent") or "").lower():
        # A move that goes somewhere, and works, takes the story there: as a real
        # narrator says where the hero now is.
        location = "The lamp room"
    scene = {
        "outcome_echo": echo,
        "narration": narration,
        "location": location,
        "situation": f"Turn {turn}: the situation has moved on after the last action.",
        "whereabouts": f"Turn {turn}: everyone is where the scene left them.",
        "journal": f"Turn {turn}: {str(ctx.get('intent') or 'the hero acted')[:120]} ({echo}).",
        "earned": "none",
        "choices": choices,
        "threat": {"name": "", "tier": "none"},
        "item_gained": "",
        "item_used": "",
        "picture": f"A lone figure by lantern light in {ctx.get('location') or 'a quiet place'}.",
        "people": people,
    }
    if ctx.get("mode") in ("finale", "crossroads"):
        scene["moment"] = (
            "Everyone with a stake in this is here now, and each of them is looking at you. "
            "Nothing more can be put off: what happens next is yours to decide, and it will "
            "not be undone."
        )
    if actors:
        del scene["outcome_echo"]
        scene["outcomes"] = [{"who": a["name"], "result": a["echo"]} for a in actors]
        scene["item_who"] = "none"
    return scene


def fake_opening(request: LLMRequest) -> dict[str, Any]:
    ctx = request.meta.get("context", {})
    prompt = " ".join(str(ctx.get("prompt", "a strange place")).split())
    words = [w.strip(".,!?\"'") for w in prompt.split()]
    title = " ".join(w.capitalize() for w in words[:4]) or "An Untitled Story"
    named = next((w for w in words if w.istitle() and len(w) > 3), "")
    inspired = named if "like" in prompt.lower().split() else ""
    others = [
        ("Bram Hollis", "a carter who knows every road", "might"),
        ("Sela Quill", "a clerk with a locksmith's hands", "agility"),
        ("Odo Marsh", "a preacher nobody quite believes", "presence"),
        ("Wren Tully", "a hedge-witch's runaway apprentice", "spirit"),
        ("Jory Pike", "a poacher gone honest", "wits"),
    ]
    companions = [
        {
            "name": name,
            "concept": concept,
            "look": f"{concept}, travel-stained and wary",
            "items": ["a pack", "a waterskin", "a keepsake"],
            "stats": {s: (2 if s == best else 0) for s in
                      ("might", "agility", "wits", "presence", "spirit")},
        }
        for name, concept, best in others[: int(ctx.get("companions") or 0)]
    ]  # fmt: skip
    extra = {"companions": companions} if companions else {}
    return {
        **extra,
        "title": title,
        "pitch": prompt[:150],
        "premise": f"You are the one sent to see to it. {prompt[:150].rstrip('. ')}.",
        "tone": "wry adventure",
        "house": "ink",
        "style": "warm lamplight and deep shadow",
        "colours": {"ground": "ink", "light": "amber"},
        "inspired_by": inspired,
        "goal": "Find out what is wrong here and put it right before dawn.",
        "stakes": "Everyone who lives here.",
        "clock": {"unit": "hours", "until": "dawn", "steps": 4},
        "hero": {
            "name": "Rowan Ashby",
            "concept": "a traveller with good boots",
            "look": "a lean traveller in a weathered coat, lantern in hand",
            "items": ["a lantern", "a coil of rope", "a pocket knife"],
            "stats": {"might": 0, "agility": 1, "wits": 2, "presence": 1, "spirit": -1},
        },
        "chapter": {
            "title": "Arrival",
            "objective": {"id": "first_signs", "label": "signs of trouble", "total": 2,
                          "lead": "Look for what is out of place"},
        },
        "scene": {
            "location": "The edge of it all",
            "situation": "The traveller has just arrived and something is plainly wrong.",
            "narration": (
                f"You arrive at dusk, and the first thing you notice is the quiet. {prompt[:80]} "
                "That is what you were told to expect, and it is nothing like what you find. "
                "A door stands open that should be shut. A light burns where no one lives. "
                "Somebody has been waiting for a stranger, and it may as well be you."
            ),
            "picture": "A lone traveller with a lantern at the edge of a quiet place at dusk.",
            "choices": [
                {"label": "Look for what is out of place", "kind": "search", "stat": "wits",
                 "difficulty": "routine", "risk": "none", "objective": "first_signs"},
                {"label": "Go through the open door", "kind": "go", "stat": "agility",
                 "difficulty": "routine", "risk": "trouble", "objective": "first_signs"},
                {"label": "Call out a greeting", "kind": "talk", "stat": "none",
                 "difficulty": "none", "risk": "none", "objective": "none"},
            ],
        },
    }  # fmt: skip


def fake_plan(request: LLMRequest) -> dict[str, Any]:
    ctx = request.meta.get("context", {})
    wanted = int(ctx.get("chapters", 3))
    first = list(
        ctx.get("first_objectives") or [{"id": "first_signs", "label": "signs", "total": 2}]
    )
    chapters: list[dict[str, Any]] = [
        {
            "title": str(ctx.get("first_title") or "Arrival"),
            "premise": "Nothing here is an accident, and the first signs say so.",
            "exit": "The signs point to one place, and it is not a safe one.",
            "push": "Someone slips a warning under the door.",
            "objectives": [
                {"id": str(o["id"]), "label": str(o["label"]), "total": int(o.get("total", 1)),
                 "lead": "Look for what is out of place",
                 "hidden": "Each sign was left on purpose by the one who needs help."}
                for o in first
            ],
        }
    ]  # fmt: skip
    middles = [
        ("The Locked Room", "locked_room", "get into the locked room"),
        ("The Bargain", "bargain", "strike the bargain"),
        ("The Long Night", "long_night", "last the night"),
    ]
    for index in range(1, wanted - 1):
        title, oid, label = middles[(index - 1) % len(middles)]
        chapters.append(
            {
                "title": title,
                "premise": "What stands in the way is a person, not a wall.",
                "exit": "The way to the heart of it lies open.",
                "push": "The one in the way makes the first move.",
                "objectives": [{"id": f"{oid}_{index}", "label": label, "total": 1,
                                "lead": "Press on toward the heart of it",
                                "hidden": "The keeper of the way can be persuaded or outwitted."}],
            }
        )  # fmt: skip
    if wanted > 1:
        chapters.append(
            {
                "title": "Before Dawn",
                "premise": "It all comes down to one act before the light.",
                "exit": "It is done, one way or another.",
                "push": "The sky begins to pale.",
                "objectives": [{"id": "put_right", "label": "put it right", "total": 1,
                                "lead": "Do what must be done",
                                "hidden": "The thing can be mended only by giving something up."}],
            }
        )  # fmt: skip
    return {
        "truth": "The one who caused the trouble did it to protect someone, and is ashamed.",
        "shape": "mystery",
        "chapters": chapters,
        "finale": "At the heart of it, the traveller must choose between justice and mercy.",
        "people": [
            {"name": "Orla Venn", "role": "the one who caused the trouble",
             "wants": "To keep someone she loves out of it.",
             "look": "a tall woman of fifty in a grey travelling cloak, ink on her fingers"},
            {"name": "Tobias Marr", "role": "the one she is protecting",
             "wants": "To be left alone.",
             "look": "a thin man of twenty in a patched coat, a scar through one eyebrow"},
        ],  # fmt: skip
        # Two choices, as a plan is asked for: one put where the first chapter closes and
        # lived with, one for the finale. A story of one chapter has the finale's alone.
        "flags": [
            *([{"key": "kept_her_secret", "meaning": "what was found was kept from the others",
                "lead": "Keep what you found quiet", "chapter": 1,
                "taken": "Orla Venn trusts the traveller now, and speaks freely to them.",
                "refused": "Orla Venn knows she was talked about, and guards every word."}]
              if wanted > 1 else []),
            {"key": "showed_mercy", "meaning": "the one responsible was forgiven",
             "lead": "Forgive the one responsible", "chapter": 0, "taken": "", "refused": ""},
        ],
        "places": [
            {"name": "The inn yard", "look": "a cobbled yard behind a timbered inn",
             "at": "middle"},
            {"name": "The locked room", "look": "a shuttered upper room over a stable",
             "at": "top"},
            {"name": "The mill", "look": "a watermill on a dark stream", "at": "left"},
            {"name": "The crossroads", "look": "a stone waymark where four roads meet",
             "at": "bottom right"},
        ],
        "endings": [
            *([{"id": "mercy_kept", "title": "A Kinder Morning, and a Kept Word",
                "sketch": "It is mended and forgiven, and nobody else ever knew.",
                "when": [{"flag": "kept_her_secret", "value": True},
                         {"flag": "showed_mercy", "value": True}]}]
              if wanted > 1 else []),
            {"id": "mercy", "title": "A Kinder Morning", "sketch": "It is mended, and forgiven.",
             "when": [{"flag": "showed_mercy", "value": True}]},
            {"id": "justice", "title": "A Clear Morning",
             "sketch": "It is mended, and answered for.",
             "when": []},
        ],
    }  # fmt: skip


def fake_retelling(request: LLMRequest) -> dict[str, Any]:
    """Three chapters that say where they came from, long enough to pass for a retelling."""
    ctx = request.meta.get("context", {})
    hero = str(ctx.get("hero") or "The traveller")
    filler = (
        "The road was long and the night was longer, and nothing on it gave itself up "
        "without being asked twice. There were doors that opened and doors that did not, "
        "and a choice at each of them that could not be taken back once it was made."
    )
    parts = (("How It Began", "set out"), ("How It Turned", "pressed on"),
             ("How It Ended", "came to the end of it"))  # fmt: skip
    return {
        "chapters": [
            {
                "title": title,
                "text": f"{hero} {did} in {ctx.get('title') or 'the story'}. {filler}",
                "picture": f"A lone figure with a lantern, chapter {n} of the tale, at dusk.",
            }
            for n, (title, did) in enumerate(parts, start=1)
        ]
    }


def fake_factions(request: LLMRequest) -> dict[str, Any]:
    return {
        "factions": [
            {"name": "The Tide Wardens", "wants": "to seal the harbour against every outside ship"},
            {
                "name": "The Ash Court",
                "wants": "to dig up the old crown and set it on a living head",
            },
            {"name": "The Quiet Ledger", "wants": "to hold every debt on the coast themselves"},
        ]
    }


def fake_walk_scene(request: LLMRequest) -> dict[str, Any]:
    """The parts of a place to step into, plain enough to pass every check."""
    return {
        "subject": "the lone traveller",
        "base": (
            "A lone traveller in a weathered coat on a stone quay at dusk. The world contains "
            "EXACTLY ONE iron lamp post straight ahead at a fixed position AND EXACTLY ONE "
            "moored rowing boat on the left at a fixed position. Low mist over dark water."
        ),
        "idle": (
            "The lone traveller stands on the wet stones, coat hem stirring, breath showing "
            "in the cold air."
        ),
        "travel": (
            "The lone traveller walks on along the quay, moving directly away from the "
            "viewer, boots ringing on the wet stones."
        ),
        "actions": [
            {
                "label": "Light the lamp",
                "clause": (
                    "The lone traveller reaches up and lights the iron lamp, its glow "
                    "spreading over the stones, and lowers a hand to stand as before."
                ),
            },
            {
                "label": "Untie the boat",
                "clause": (
                    "The lone traveller crouches by the rowing boat and frees its rope, the "
                    "boat drifting a hand's width, then rises and stands as before."
                ),
            },
        ],
        "still": (
            "A lone traveller in a weathered coat seen from behind at the centre of a stone "
            "quay at dusk, an iron lamp post ahead, a rowing boat moored to the left, mist "
            "on dark water."
        ),
    }


def fake_world(request: LLMRequest) -> dict[str, Any]:
    """The same place as a world model is told of it: who, where, what is around them,
    what moves, and the light."""
    return {
        "who": "a lone traveller with cropped grey hair in a weathered oilskin coat and sea boots",
        "stands": "stands on a stone quay at dusk, an unlit lantern in one hand",
        "around": (
            "An iron lamp post rises straight ahead where the quay runs on, a rowing boat is "
            "moored to the left, and stacked crab pots line the harbour wall to the right."
        ),
        "moves": (
            "The rowing boat rocks at its mooring and low mist slides over the dark water, "
            "and the wet stones of the quay shine and ring under the traveller's boots."
        ),
        "light": (
            "Blue dusk after rain, a last amber band on the horizon, wet stone and dark water."
        ),
        "aim": (
            "The iron lamp post stands at the far end of the quay: when the traveller sets "
            "the lantern to it, the lamp catches and burns gold, and the mist glows around it."
        ),
        "to_do": "Walk down the quay and light the lamp.",
        "deed": "Light the lamp",
    }


def fake_moment(request: LLMRequest) -> dict[str, Any]:
    """A story's last decision, staged: the same traveller on the same quay, held still,
    and one act for each choice that was put, in their order."""
    put = [line for line in request.user.split("in order:")[-1].splitlines() if line.strip()]
    return {
        "subject": "the lone traveller",
        "who": "a lone traveller with cropped grey hair in a weathered oilskin coat and sea boots",
        "stands": "stands on a stone quay at dusk with an unlit lantern held in one hand",
        "around": (
            "An iron lamp post rises beside the traveller, a rowing boat is moored to the "
            "left, and a grey-bearded harbourman waits by the crab pots to the right."
        ),
        "waits": "Low mist slides over the dark water and the rowing boat rocks at its mooring.",
        "light": (
            "Blue dusk after rain, a last amber band on the horizon, wet stone and dark water."
        ),
        "asks": "The lantern is in your hand. What do you do with it?",
        "acts": [
            {"does": f"The lone traveller turns to the iron lamp post: {_put(line)}."}
            for line in put
        ],
    }


def _put(line: str) -> str:
    """A choice as it was listed ("2. Force the issue"), in the words of an act."""
    return line.split(". ", 1)[-1].strip().rstrip(".").lower()


def fake_planner(request: LLMRequest) -> dict[str, Any]:
    kind = request.meta.get("context", {}).get("kind")
    if kind == "chronicle":
        return fake_retelling(request)
    if kind == "walk":
        if request.schema_name == "walk_moment":
            return fake_moment(request)
        world = request.schema_name == "walk_world"
        return fake_world(request) if world else fake_walk_scene(request)
    if kind == "factions":
        return fake_factions(request)
    if kind == "hero":
        return fake_hero(request)
    if kind == "clip":
        return fake_shot_list(request)
    return fake_opening(request) if kind == "opening" else fake_plan(request)


def fake_shot_list(request: LLMRequest) -> dict[str, Any]:
    """What happens in a longer clip, as a stand-in writer gives it: a start, and three
    things in turn. It names the keeper, as a real writer may, so that the game's taking
    of names out can be seen to work."""
    return {
        "subject": "Mira Voss stands at the foot of the lamp, a lantern in one hand.",
        "place": "The lamp room of a lighthouse, brass and salt-stained glass all round.",
        "light": "Cold storm light through the glass, and the lantern's small gold flame.",
        "mood": "A held breath before the light comes.",
        "again": "Mira Voss stands at the foot of the lamp.",
        "beats": [
            "Now she lifts the lantern to the wick. Its flame leans in the draught.",
            "Then the wick catches. Gold light climbs the brass.",
            "Suddenly the great lens turns. Light sweeps out over the black water.",
        ],
    }


def fake_hero(request: LLMRequest) -> dict[str, Any]:
    """A hero made from the player's sentence, the same way every time. A sentence that
    gives an age, or says "a child", comes back as old as it asked."""
    sentence = str(request.meta.get("context", {}).get("prompt") or "someone passing through")
    said = re.search(r"\b(\d{1,2})\b", sentence)
    age = int(said.group(1)) if said else (9 if "child" in sentence.lower() else 34)
    names = ("Corin Vale", "Ines Calder", "Tomas Wren", "Hale Merrow")
    words = [word.strip(".,;:!?") for word in sentence.split()]
    return {
        "name": names[sum(map(ord, sentence)) % len(names)],
        "concept": " ".join(words[:8]).lower(),
        "look": f"someone of {age} with a steady look, in a worn coat with one mended elbow",
        "age": age,
        "items": ["a folding knife", "a tin of matches", "a stub of pencil"],
        "stats": {"might": 0, "agility": 1, "wits": 2, "presence": 1, "spirit": -1},
        # A sentence that points at somebody says so, as a real writer is asked to.
        "borrowed": (
            "real"
            if "modelled on" in sentence.lower()
            else "story"
            if "from the film" in sentence.lower()
            else "none"
        ),
        "preys": "preys on" in sentence.lower(),
    }


def scripted_models(name: str = "fake") -> FakeLLM:
    return FakeLLM(
        {"referee": fake_referee, "narrator": fake_narrator, "planner": fake_planner}, name=name
    )
