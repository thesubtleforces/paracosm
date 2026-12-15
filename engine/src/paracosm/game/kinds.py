"""What kind of thing a choice is.

Every choice under a scene says what kind of thing the hero would be doing, from one
short list. A chat shows a kind as an emoji, always the same one, and the app draws it.

Before this the narrator picked any emoji it liked for each choice. No two scenes agreed
on what a picture meant, the app could show nothing but a chat's emoji, and the mark for
"anything else" was the sparkle that every AI product wears.

The list is the app's set of drawn icons (``app/src/components/icon-paths.ts``); a test
holds the two together, and a third copy, the narrator's instructions, to both.
"""

from __future__ import annotations

# kind: the emoji a chat shows for it. The narrator is given the names and what each
# covers (prompts/narrator.md); it never chooses an emoji. No two may be mistaken for each
# other at the size of a button: "use" was a raised hand until it stood beside the raised
# hand of a refusal, and "think" a thought balloon until it stood beside the speech
# balloon of "talk".
KINDS: dict[str, str] = {
    "look": "👀",
    "search": "🔎",
    "read": "📖",
    "think": "🧠",
    "talk": "💬",
    "persuade": "🤝",
    "trick": "🃏",
    "trade": "💰",
    "go": "👣",
    "climb": "🧗",
    "run": "🏃",
    "sneak": "🤫",
    "steer": "🧭",
    "fight": "⚔️",
    "guard": "🛡",
    "heal": "🩹",
    "use": "🎒",
    "make": "🔨",
    "open": "🔓",
    "rest": "💤",
}

# A choice that is none of them. Its mark in a chat is a plain one, and the app draws a
# plain one too.
OTHER = "other"
OTHER_EMOJI = "▫️"

# Two kinds only the game gives: a decision the finale puts to the player, and the way to
# refuse them all. A narrator is not offered these.
DECIDE = "decide"
REFUSE = "refuse"
OWN: dict[str, str] = {DECIDE: "⚖️", REFUSE: "✋"}

# What a narrator may answer with.
OFFERED: tuple[str, ...] = (*KINDS, OTHER)


# The verb a label opens on, for the few choices no narrator wrote: a lead taken from the
# story's plan, an opening in a world file that names no kind. It is no judge of what a
# narrator said: a narrator's own word always stands.
# fmt: off
VERBS: dict[str, tuple[str, ...]] = {
    "look": ("look", "watch", "examine", "inspect", "study", "check", "observe", "survey",
             "scout", "count", "peer", "listen"),
    "search": ("search", "find", "hunt", "track", "trace", "sweep", "comb", "seek",
               "investigate", "dig"),
    "read": ("read", "decipher", "translate", "consult"),
    "think": ("think", "recall", "remember", "plan", "consider", "work out", "weigh"),
    "talk": ("ask", "talk", "speak", "call", "question", "tell", "greet", "answer", "warn",
             "confront", "say", "hail"),
    "persuade": ("persuade", "convince", "plead", "appeal", "rally", "reason", "negotiate",
                 "bargain", "beg", "urge", "win", "promise"),
    "trick": ("trick", "lie", "bluff", "distract", "disguise", "pretend", "fake",
              "impersonate", "mislead"),
    "trade": ("buy", "sell", "trade", "pay", "bribe", "barter", "offer", "hire"),
    "go": ("go", "follow", "walk", "head", "enter", "leave", "cross", "return", "approach",
           "descend", "continue", "push on", "turn back"),
    "climb": ("climb", "jump", "leap", "swim", "scale", "squeeze", "crawl", "dive", "vault"),
    "run": ("run", "chase", "flee", "race", "sprint", "escape", "dash", "bolt"),
    "sneak": ("sneak", "hide", "creep", "slip", "steal", "tail", "shadow", "eavesdrop",
              "pickpocket", "lurk"),
    "steer": ("steer", "ride", "drive", "sail", "pilot", "row", "navigate", "dock", "fly"),
    "fight": ("fight", "attack", "strike", "charge", "shoot", "stab", "wrestle", "tackle",
              "hit", "ambush", "kill"),
    "guard": ("guard", "defend", "block", "shield", "protect", "hold", "brace", "stand",
              "barricade"),
    "heal": ("heal", "tend", "bandage", "comfort", "calm", "soothe", "treat", "nurse",
             "revive"),
    "use": ("use", "take", "grab", "pick", "pull", "light", "throw", "ring", "wield", "carry",
            "lift", "turn", "raise", "pour", "play"),
    "make": ("make", "build", "mend", "repair", "fix", "rig", "cook", "craft", "shore", "brew",
             "patch"),
    "open": ("open", "unlock", "force", "break", "pry", "smash", "pick the", "crack"),
    "rest": ("rest", "wait", "sleep", "sit", "stay", "pause", "camp"),
}
# fmt: on
_BY_VERB: dict[str, str] = {verb: kind for kind, verbs in VERBS.items() for verb in verbs}


def guess(label: str) -> str:
    """The kind a label's opening verb points to, or ``other``. For a choice no narrator
    wrote."""
    words = str(label).lower().replace(",", " ").split()
    if not words:
        return OTHER
    two = " ".join(words[:2])
    return _BY_VERB.get(two) or _BY_VERB.get(words[0]) or OTHER


def settle(choices: object) -> int:
    """Make each raw choice of a model's answer name a kind on the list, before the answer
    is held to its schema. Returns how many had to be put right.

    A kind is a picture beside a button. A narrator that answers with a word off the list,
    or with none, has not got the scene wrong: the choice is shown with the plain mark,
    and nobody's turn is spent on a second try for it.
    """
    if not isinstance(choices, list):
        return 0
    fixed = 0
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        choice.pop("emoji", None)  # what a narrator answered with before there were kinds
        if choice.get("kind") not in OFFERED:
            choice["kind"] = OTHER
            fixed += 1
    return fixed


def kind_of(value: object) -> str:
    """The kind a narrator named, or ``other`` for anything not on the list."""
    return value if isinstance(value, str) and value in KINDS else OTHER


def emoji_of(kind: str) -> str:
    """The one emoji a chat shows for a kind."""
    return KINDS.get(kind) or OWN.get(kind) or OTHER_EMOJI
