"""A small built-in story for tests, the drill and terminal play.

It is a demonstration, not one of the launch worlds: its plan is in the repository, so it
has no secrets worth keeping. The launch worlds keep their plans in the data folder.
"""

from __future__ import annotations

from paracosm.game.kinds import emoji_of
from paracosm.game.models import Character, PendingChoice
from paracosm.game.spine import (
    ClockSpec,
    Ending,
    FlagSpec,
    Spine,
    SpineChapter,
    SpineObjective,
    SpinePerson,
    SpinePlace,
)
from paracosm.game.worlds import Opening, World, WorldLibrary
from paracosm.media.styles import styled

DEMO_ID = "drowned-light"


# Storm slate, and the lamp's own gold: the demonstration story's colours, so that the
# checks that play it see a story change the app's colours and change them back.
DEMO_LOOK = {
    "ground": "#0D171A",
    "surface": "#152327",
    "line": "#26393E",
    "text": "#E7F0EE",
    "muted": "#9BB0AE",
    "accent": "#FFC56B",
    "on_accent": "#231503",
}


def demo_world(world_id: str = DEMO_ID, title: str = "The Drowned Light") -> World:
    return World(
        id=world_id,
        title=title,
        emoji="🗼",
        genre="storm-night mystery",
        hook="The lamp has gone dark. Out past the reef, a ship is still coming.",
        pitch=(
            "You are the lighthouse keeper's apprentice on the night the lamp goes dark. "
            "A ship is feeling its way toward the reef with forty people aboard. Relight "
            "the lamp before it strikes."
        ),
        goal="Relight the lamp before the supply ship reaches the reef.",
        stakes="Forty souls aboard the Marguerite.",
        tone="tense maritime mystery",
        rating="PG-13",
        house="ink",
        style=styled("ink", "storm blues and lamplight gold"),
        look=dict(DEMO_LOOK),
        shape="mystery",
        first_chapter_title="The Dark Tower",
        first_objectives=[{"id": "lamp_faults", "label": "lamp faults found", "total": 2}],
        clock={"unit": "hours", "until": "the ship reaches the reef", "steps": 3, "every_turns": 4},
        opening=Opening(
            location="The foot of the lighthouse stair",
            situation="The lamp is dark, the keeper is missing, and a ship is feeling for the reef.",
            narration=(
                "Rain comes sideways off the sea and the lighthouse stands over you, dark from "
                "foot to crown. It should be burning. Somewhere out in the black, the Marguerite "
                "is feeling her way toward the reef with forty souls aboard and no light to "
                "steer by. The keeper's door hangs open. His lantern lies on the bottom step, "
                "still warm."
            ),
            picture="A dark lighthouse on a storm-lashed rock at night, an open door at its foot.",
            choices=[
                PendingChoice(
                    key="1",
                    label="Climb to the lamp room",
                    emoji=emoji_of("climb"),
                    kind="climb",
                    stat="agility",
                    difficulty="routine",
                    risk="harm",
                    objective="lamp_faults",
                ),
                PendingChoice(
                    key="2",
                    label="Search the keeper's quarters",
                    emoji=emoji_of("search"),
                    kind="search",
                    stat="wits",
                    difficulty="routine",
                    risk="time",
                    objective="lamp_faults",
                ),
                PendingChoice(
                    key="3",
                    label="Pick up the keeper's lantern",
                    emoji=emoji_of("use"),
                    kind="use",
                    stat=None,
                ),
            ],  # fmt: skip
        ),
        cast=[
            Character(
                seat="a",
                name="Mira Voss",
                concept="the keeper's apprentice",
                stats={"might": 0, "agility": 1, "wits": 2, "presence": 0, "spirit": 1},
                hp=10,
                hp_max=10,
                inventory=["oilskin coat", "tinderbox"],
                look="a wiry young woman in a patched oilskin, dark hair plastered by rain",
            ),
            Character(
                seat="a",
                name="Tobias Kell",
                concept="a pilot off the harbour boats",
                stats={"might": 2, "agility": 1, "wits": 0, "presence": 1, "spirit": 0},
                hp=12,
                hp_max=12,
                inventory=["boat hook", "flask of rum"],
                look="a broad man with a salt-grey beard and a pilot's brass whistle",
            ),
        ],  # fmt: skip
    )


def demo_spine() -> Spine:
    return Spine(
        goal="Relight the lamp before the supply ship reaches the reef.",
        stakes="Forty souls aboard the Marguerite.",
        truth=(
            "The keeper, Aldous Brine, put the lamp out himself. Wreckers from the cove "
            "promised him a share of the Marguerite's cargo, and he has hidden the lens "
            "crank in the oil store to make sure the light stays dark."
        ),
        shape="mystery",
        clock=ClockSpec(unit="hours", until="the ship reaches the reef", steps=3, every_turns=4),
        chapters=[
            SpineChapter(
                title="The Dark Tower",
                premise="The lamp did not fail. It was put out, and the signs are there to read.",
                objectives=[
                    SpineObjective(
                        id="lamp_faults",
                        label="lamp faults found",
                        total=2,
                        lead="Examine the lamp mechanism",
                        hidden="The wick was trimmed to nothing on purpose; the lens crank is missing.",
                        leads=["Examine the lamp mechanism", "Check the lens and its gear"],
                    )
                ],  # fmt: skip
                exit="A wreckers' signal fire flares on the cove below: someone wants the ship lost.",
                push="A gust slams the tower door and the missing crank's empty bracket rattles loose.",
                turn_limit=4,
            ),
            SpineChapter(
                title="The Keeper's Bargain",
                premise="Brine is hiding in the oil store with the crank, half ashamed already.",
                objectives=[
                    SpineObjective(
                        id="crank",
                        label="recover the lens crank",
                        total=1,
                        lead="Go down to the oil store",
                        hidden="Brine gives the crank up if shamed or outwitted; he fights if cornered.",
                    )
                ],  # fmt: skip
                exit="The crank is in hand and the ship's bell is close enough to hear.",
                push="Brine bolts from the oil store with the crank, making for the cliff path.",
                turn_limit=4,
            ),
            SpineChapter(
                title="The Light",
                premise="Fit the crank, turn the lens, and light the lamp while the wreckers come.",
                objectives=[
                    SpineObjective(
                        id="lamp_lit",
                        label="relight the lamp",
                        total=1,
                        lead="Fit the crank and light the lamp",
                        hidden="The oil is fouled with seawater; the rum or dry tinder will catch it.",
                    )
                ],  # fmt: skip
                exit="The beam swings out over the water.",
                push="The wreckers reach the stair. There is one chance left to light it.",
                turn_limit=3,
            ),
        ],
        finale="The beam finds the Marguerite a cable's length from the reef, and she turns.",
        # The two the story turns on. Each has a look, as every plan's people do: it is
        # what their face is drawn from.
        people=[
            SpinePerson(
                name="Aldous Brine",
                role="the keeper of the light",
                wants="His share of the Marguerite's cargo, and never to be found out.",
                look=(
                    "a heavyset man of sixty with a grey beard, in a tarred oilskin coat, "
                    "lamp-black on his hands"
                ),
            ),
            SpinePerson(
                name="Nell Harrow",
                role="the wreckers' lookout",
                wants="The ship on the reef, and nobody left to say who lit the fire.",
                look=(
                    "a wiry woman of thirty in a patched sea-cloak, a brass spyglass at her belt"
                ),
            ),
        ],
        # Where the story goes: what its map is drawn from. It opens in the first.
        places=[
            SpinePlace(
                "The lighthouse stair", "a white lighthouse tower on a black rock", "middle"
            ),
            SpinePlace("The lamp room", "a dark glass lantern room with a gallery rail", "top"),
            SpinePlace("The keeper's quarters", "a low stone cottage with one lit window", "left"),
            SpinePlace("The oil store", "a squat brick shed with an iron door", "bottom left"),
            SpinePlace("The cliff path", "a narrow path along the edge of a cliff", "right"),
            SpinePlace("The cove", "a shingle cove with a signal fire burning", "bottom right"),
        ],
        flags=[
            FlagSpec(
                key="spared_brine",
                meaning="the keeper was shown mercy, not handed over",
                lead="Give Brine a second chance",
            )
        ],
        endings=[
            Ending(
                id="mercy",
                title="A Light and a Second Chance",
                when={"spared_brine": True},
                sketch="The ship is saved and Brine stands his watch again, a changed man.",
            ),
            Ending(
                id="saved",
                title="The Light Returns",
                sketch="The ship is saved; Brine is taken down to the harbour in irons at dawn.",
            ),
        ],  # fmt: skip
    )


def demo_library() -> WorldLibrary:
    library = WorldLibrary()
    library.add(demo_world(), demo_spine())
    return library
