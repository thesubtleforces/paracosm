"""The house styles: five hand-made ways to draw, and every story's pictures are one of them.

A picture asked of a model with no direction comes back with the glossy rendered look that
every such picture shares, and a game told in those looks like every other. So a story's
pictures are drawn in one of five ways a person might have made them: painted, cut, inked,
printed, or painted as the pulp magazines were. A story is given one, once: by hand for a
story on the shelf, by its opening's writer for a story a player describes.

The style's own sentence goes first in every prompt, word for word, and after it the
story's own colours and light. That is what makes every picture of a story look as if one
hand drew it, and the pictures of two stories look like two stories.

Each sentence says a way of drawing, never a thing: no paper, no print, no cover. (Even
"colours printed in layers" brought back a print's border two times in three.) The
first five named their object ("on textured paper", "on cream paper", "deckled paper", a
"paperback cover"), and the model drew the object: the picture, and round it the paper's
edge. Shown in an arch, that edge was a gap at each side (the owner's first play-through,
24 December 2026). And three of the first five were in two colours, which the owner found
"so stylized, it hinders being able to see the detail of the actual scene": all five are
in full colour now, with figures and objects drawn clearly (their choice, the same day,
from the same scenes drawn both ways).
"""

from __future__ import annotations

# The name a story's file or an opening's writer says, and the sentence the picture model
# is given. Change a word and the look changes: these are the sentences of the samples
# the owner chose from (docs/design/BRAND.md).
HOUSE: dict[str, str] = {
    "gouache": (
        "Gouache painting, opaque colour, visible brushwork, a full natural palette, figures "
        "and objects drawn clearly, fine detail"
    ),
    "linocut": (
        "Hand-coloured woodcut-style illustration, bold carved black lines, many flat colours, "
        "figures and objects drawn clearly, fine detail"
    ),
    "ink": (
        "Pen and ink drawing in full watercolour, fine cross-hatching, natural colours, "
        "figures and objects drawn clearly, fine detail"
    ),
    "print": (
        "Screen print illustration, crisp ink outlines, flat shapes in six ink colours, fine "
        "halftone shading, figures and objects drawn clearly, fine detail"
    ),
    "pulp": (
        "Pulp adventure illustration of the 1950s painted in oils, dramatic light, saturated "
        "colour, figures and objects drawn clearly, fine detail"
    ),
}
# What each is called where a person reads it.
NAMES: dict[str, str] = {
    "gouache": "Gouache",
    "linocut": "Colour woodcut",
    "ink": "Ink and watercolour",
    "print": "Screen print",
    "pulp": "Pulp adventure",
}
DEFAULT = "gouache"  # the gentlest of them, where a writer names none
# Every one of them paints in full colour, so in every one a face is told to keep the
# colour of skin: a palette of gold and turquoise, taken at its word, painted a woman
# turquoise.
PAINTED = tuple(HOUSE)
SKIN = "Natural skin tones."
# The sentences of the three that painted in full colour before 24 December 2026. A story
# begun before then keeps the style it began with, word for word, and its faces still
# keep the colour of skin.
_PAINTED_BEFORE = (
    "Gouache illustration on textured paper",
    "Pen and ink drawing with watercolour wash",
    "Painted pulp paperback cover illustration",
)
# A story's own colours lead its pictures and do not fence them in. Set down bare after
# the style ("Torch orange and slate blue, low firelight."), they were taken for the only
# two colours there were.
LEANS = "The palette leans to"


def settle(said: object) -> str:
    """A writer's word as it may be held to a schema: one of the five, and the plain one
    in place of anything else. How a story is drawn is never what its opening is sent
    back for."""
    return said if isinstance(said, str) and said in HOUSE else DEFAULT


def painted(style: str) -> bool:
    """Whether a story's whole style is one of those that paint in full colour: every one
    of today's, and three of those a story may have begun with."""
    leads = (*(HOUSE[house] for house in PAINTED), *_PAINTED_BEFORE)
    return any(style.startswith(lead) for lead in leads)


def styled(house: str, own: str) -> str:
    """A story's whole style, as the picture model is given it: the house style word for
    word, then the story's own colours and light. A story with no house style (one begun
    before there were any) keeps its own words as they are."""
    own = " ".join(str(own).split()).strip().rstrip(".")
    lead = HOUSE.get(house)
    if lead is None:
        return own
    if not own:
        return lead
    return f"{lead}. {LEANS} {own[0].lower()}{own[1:]}"
