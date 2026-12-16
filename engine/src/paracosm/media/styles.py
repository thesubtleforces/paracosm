"""The house styles: five hand-made ways to draw, and every story's pictures are one of them.

A picture asked of a model with no direction comes back with the glossy rendered look that
every such picture shares, and a game told in those looks like every other. So a story's
pictures are drawn in one of five ways a person might have made them: painted, cut,
inked, printed, or painted for the cover of a paperback. A story is given one, once: by
hand for a story on the shelf, by its opening's writer for a story a player describes.

The style's own sentence goes first in every prompt, word for word, and after it the
story's own colours and light. That is what makes every picture of a story look as if one
hand drew it, and the pictures of two stories look like two stories.
"""

from __future__ import annotations

# The name a story's file or an opening's writer says, and the sentence the picture model
# is given. The sentences are those of the five samples of one scene the owner chose on a
# board (docs/design/BRAND.md), less each sample's own colours: change a word and the
# look changes.
HOUSE: dict[str, str] = {
    "gouache": (
        "Gouache illustration on textured paper, flat opaque colour, visible brushwork, "
        "soft edges, a limited palette"
    ),
    "linocut": (
        "Linocut print, bold carved black lines, two flat ink colours on cream paper, "
        "visible gouge marks, slightly out of register"
    ),
    "ink": (
        "Pen and ink drawing with watercolour wash, fine cross-hatching, loose washes of "
        "two colours, deckled paper"
    ),
    "print": (
        "Two-colour risograph print, coarse halftone dots, flat overlapping shapes with no "
        "gradients, the two inks slightly out of register"
    ),
    "pulp": (
        "Painted pulp paperback cover illustration of the 1950s, dramatic light, saturated "
        "oils, slightly worn print texture"
    ),
}
# What each is called where a person reads it.
NAMES: dict[str, str] = {
    "gouache": "Gouache",
    "linocut": "Linocut",
    "ink": "Ink and wash",
    "print": "Two-colour print",
    "pulp": "Pulp cover",
}
DEFAULT = "gouache"  # the gentlest of them, where a writer names none
# The three that paint in full colour. In those a face is told to keep the colour of skin:
# "a limited palette" of gold and turquoise, taken at its word, painted a woman turquoise.
# The two that print in two inks draw a face in their inks, which is what they are.
PAINTED = ("gouache", "ink", "pulp")
SKIN = "Natural skin tones."


def settle(said: object) -> str:
    """A writer's word as it may be held to a schema: one of the five, and the plain one
    in place of anything else. How a story is drawn is never what its opening is sent
    back for."""
    return said if isinstance(said, str) and said in HOUSE else DEFAULT


def painted(style: str) -> bool:
    """Whether a story's whole style is one of those that paint in full colour."""
    return any(style.startswith(HOUSE[house]) for house in PAINTED)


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
    return f"{lead}. {own[0].upper()}{own[1:]}"
