"""A story's own colours.

By itself the app is quiet: ink, and lamplight for what can be tapped. Inside a story it
wears that story's colours (docs/design/BRAND.md). A starter story's are set by hand in
its world file. A story a player describes is given two words by its opening's writer,
where it happens and the one light in it, and the set is built from those here.

The game cannot take colours from a story's picture: it installs nothing on the server
it runs on, and reading a picture's pixels needs a library it does not have.

Every set is checked before it is used. Words must be readable on the ground and on a
card, and so must the accent, which is also set as words (the goal, a choice's chance).
A set that cannot be read is not mended by guesswork: the story wears the quiet look.
"""

from __future__ import annotations

import colorsys
import re
from collections.abc import Mapping

# What each colour is for. ``ground`` is the page, ``surface`` a card or a button on it,
# ``line`` a border, ``text`` and ``muted`` the words, ``accent`` what can be tapped and
# what is the player's, ``on_accent`` the words on a button of that colour.
ROLES: tuple[str, ...] = ("ground", "surface", "line", "text", "muted", "accent", "on_accent")

# The app by itself. Its own copy is app/src/constants/theme.ts; a test holds the two
# together.
QUIET: dict[str, str] = {
    "ground": "#12141B",
    "surface": "#1B1E28",
    "line": "#2E3240",
    "text": "#EEEAE0",
    "muted": "#A8ACB8",
    "accent": "#F6DFA8",
    "on_accent": "#1B1D24",
}

# Body words against what they stand on: the ratio the accessibility guidelines ask of
# text at reading size.
READABLE = 4.5

# Every pair of colours that is set as words on something.
PAIRS: tuple[tuple[str, str], ...] = (
    ("text", "ground"),
    ("text", "surface"),
    ("muted", "ground"),
    ("muted", "surface"),
    ("accent", "ground"),
    ("accent", "surface"),
    ("on_accent", "accent"),
)

_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def _channels(colour: str) -> tuple[float, float, float]:
    return (int(colour[1:3], 16) / 255, int(colour[3:5], 16) / 255, int(colour[5:7], 16) / 255)


def luminance(colour: str) -> float:
    """How light a colour is, from 0 (black) to 1 (white), as the eye weighs it."""

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in _channels(colour))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """How far apart two colours are in lightness: 1 for the same, 21 for black on white."""
    lighter, darker = sorted((luminance(one), luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def unreadable(look: Mapping[str, str]) -> list[str]:
    """Each pair of a set whose words could not be read, as "text on surface"."""
    return [f"{words} on {under}" for words, under in PAIRS
            if contrast(look[words], look[under]) < READABLE]  # fmt: skip


def checked(raw: object) -> dict[str, str]:
    """A set of colours as it may be used, or an empty one: the quiet look.

    Empty when anything is missing or is not a colour, and when any words on it could not
    be read. Nothing here is put right: a set that is nearly readable is not readable.
    """
    if not isinstance(raw, Mapping):
        return {}
    look: dict[str, str] = {}
    for role in ROLES:
        colour = raw.get(role)
        if not isinstance(colour, str) or not _HEX.fullmatch(colour):
            return {}
        look[role] = colour.upper()
    return {} if unreadable(look) else look


def is_light(look: Mapping[str, str]) -> bool:
    """Whether a set is a light page with dark words (a sunlit story), not a dark one."""
    return luminance(look["ground"]) > luminance(look["text"])


# -- a story a player describes ---------------------------------------------------------------

# Where it happens, as a colour: a hue, and whether the page is light. The words are the
# opening writer's to choose from (prompts/opening.md).
GROUNDS: dict[str, tuple[float, bool]] = {
    "ink": (228, False),  # night, and anywhere that is no colour in particular
    "violet": (262, False),  # a city after dark
    "sea": (198, False),  # deep water, ice at night
    "forest": (135, False),  # woods, moss, a garden gone wild
    "earth": (26, False),  # caves, mines, old wood
    "wine": (338, False),  # velvet, blood, a theatre
    "snow": (212, True),  # cold daylight
    "sand": (40, True),  # sun, desert, old paper
    "mist": (150, True),  # a grey morning, a marsh
}

# The one light in it.
LIGHTS: dict[str, float] = {
    "gold": 42,
    "amber": 26,
    "rose": 344,
    "red": 4,
    "teal": 172,
    "cyan": 192,
    "green": 112,
    "violet": 268,
}

DEFAULT_GROUND = "ink"
DEFAULT_LIGHT = "gold"


def _hex(hue: float, lightness: float, saturation: float) -> str:
    red, green, blue = colorsys.hls_to_rgb((hue % 360) / 360, lightness, saturation)
    return f"#{round(red * 255):02X}{round(green * 255):02X}{round(blue * 255):02X}"


def _until_readable(hue: float, lightness: float, saturation: float, under: tuple[str, ...],
                    step: float) -> str:  # fmt: skip
    """A colour of this hue that can be read on everything in ``under``: its lightness is
    moved a step at a time, away from what it stands on, until it can."""
    colour = _hex(hue, lightness, saturation)
    for _ in range(40):
        if all(contrast(colour, below) >= READABLE for below in under):
            break
        lightness = min(0.97, max(0.03, lightness + step))
        colour = _hex(hue, lightness, saturation)
    return colour


def build(ground_hue: float, light_hue: float, light_page: bool) -> dict[str, str]:
    """A set of colours from two hues: the ground's and the one light's. Readable by
    construction, and checked all the same."""
    if light_page:
        ground = _hex(ground_hue, 0.90, 0.50)
        surface = _hex(ground_hue, 0.96, 0.60)
        line = _hex(ground_hue, 0.78, 0.32)
        text = _until_readable(ground_hue, 0.14, 0.30, (ground, surface), -0.02)
        muted = _until_readable(ground_hue, 0.36, 0.18, (ground, surface), -0.02)
        accent = _until_readable(light_hue, 0.30, 0.78, (ground, surface), -0.02)
        on_accent = "#FFFFFF"
    else:
        ground = _hex(ground_hue, 0.095, 0.38)
        surface = _hex(ground_hue, 0.145, 0.34)
        line = _hex(ground_hue, 0.25, 0.28)
        text = _until_readable(ground_hue, 0.92, 0.28, (ground, surface), 0.02)
        muted = _until_readable(ground_hue, 0.70, 0.14, (ground, surface), 0.02)
        accent = _until_readable(light_hue, 0.72, 0.80, (ground, surface), 0.02)
        on_accent = _hex(light_hue, 0.10, 0.45)
    return checked({
        "ground": ground, "surface": surface, "line": line, "text": text, "muted": muted,
        "accent": accent, "on_accent": on_accent,
    })  # fmt: skip


def named(ground: object, light: object) -> dict[str, str]:
    """The colours of a described story, from its opening writer's two words. A word that
    is not on a list is read as the plain one beside it; with neither on its list, the
    story wears the quiet look. Anything may be sent in a word's place: only a word on
    its list is read as one."""
    where = ground if isinstance(ground, str) and ground in GROUNDS else None
    lit = light if isinstance(light, str) and light in LIGHTS else None
    if where is None and lit is None:
        return {}
    hue, light_page = GROUNDS[where or DEFAULT_GROUND]
    return build(hue, LIGHTS[lit or DEFAULT_LIGHT], light_page)


def settle(raw: object) -> dict[str, str]:
    """A writer's two words as they may be held to a schema: each on its list, and the
    plain one in place of anything else. Which colours a story wears is never what its
    opening is sent back for."""
    given = raw if isinstance(raw, Mapping) else {}
    ground, light = given.get("ground"), given.get("light")
    return {
        "ground": ground if isinstance(ground, str) and ground in GROUNDS else DEFAULT_GROUND,
        "light": light if isinstance(light, str) and light in LIGHTS else DEFAULT_LIGHT,
    }
