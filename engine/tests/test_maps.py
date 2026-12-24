"""A story's map: one picture of its plan's places. Drawn once on the machine that wrote
the plan (or, for a story whose map is its own, once for that story), served at an address
nobody can work out, and told to a screen as marks: named where the story has been, and
nameless where it has not."""

from __future__ import annotations

import io
import json
import random
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.admin.settings import change, known
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config
from paracosm.core.jobs import Job
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.models import dump_state, load_state
from paracosm.game.spine import CELLS, SpinePlace
from paracosm.game.worlds import WorldLibrary
from paracosm.media import maps, styles
from paracosm.media.config import load_media
from paracosm.media.fal import Fal
from paracosm.media.prompts import FULL, MAX_PROMPT, map_prompt
from paracosm.media.studio import MAP_JOB
from paracosm.net import HttpError
from paracosm.store import mediastore
from paracosm.store.tables import TableStore
from paracosm.tools.starterart import draw_maps, make_maps, maps_wanted
from test_api import Client
from test_faces import MAP, Cast, cast_library, services
from test_kept import picture_at
from test_media import Vendor

KLEIN = "blackforestlabs/flux-3/klein/text-to-image"
STORYBOOK = (
    "An illustrated map of a small place seen from high above, like the endpaper map of a "
    "storybook."
)
UNLETTERED = (
    "Narrow footpaths wind between them. Nothing is written on it: no words, no letters, "
    "no labels, no numbers, no compass, no border text."
)
# Where the demonstration story's six places lie, as shares of its map: from their cells.
LAID = [(0.5, 0.5), (0.5, 0.1667), (0.1667, 0.5), (0.1667, 0.8333), (0.8333, 0.5), (0.8333, 0.8333)]


def places() -> list[SpinePlace]:
    return list(demo_spine().places)


def style() -> str:
    return demo_world().style


def map_file() -> str:
    return maps.map_name(style(), places())


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    made = services(tmp_path, home, clock, monkeypatch)
    yield made
    made.close()


# -- a map's name, and where it is kept ------------------------------------------------------------


def test_a_map_is_named_from_how_its_places_look_and_where_they_lie_and_from_no_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = map_file()
    assert maps.NAME_RE.fullmatch(name) and len(name) == 36
    # The same words are the same map, however they were spaced.
    spaced = [SpinePlace(p.name, f"  {p.look.replace(' ', '  ')}\n", p.at) for p in places()]
    assert maps.map_name(f" {style()}\n", spaced) == name
    # What a place is called is no part of it: a name is what a player learns.
    renamed = [SpinePlace(f"Somewhere {n}", p.look, p.at) for n, p in enumerate(places())]
    assert maps.map_name(style(), renamed) == name
    # Anything the picture is drawn from makes it another map.
    first, *rest = places()
    for other in (
        [replace(first, look="a red lighthouse tower on a black rock"), *rest],
        [replace(first, at="top left"), *rest],
        rest,
        [*rest, first],
    ):
        assert maps.map_name(style(), other) != name
    assert maps.map_name("gouache, warm ochres", places()) != name
    # And so does a change in how a map is asked for: every map is then drawn again.
    monkeypatch.setattr(maps, "DRAWING", maps.DRAWING + 1)
    assert map_file() != name


def test_only_places_enough_each_with_a_look_and_a_cell_can_be_drawn_as_a_map() -> None:
    first, *rest = places()
    assert maps.mappable(places()) and maps.mappable(places()[:3])
    assert not maps.mappable(places()[:2]) and not maps.mappable([])
    assert not maps.mappable([replace(first, look="  "), *rest])
    assert not maps.mappable([replace(first, at="north"), *rest])
    assert not maps.mappable([replace(first, at=""), *rest])
    # Every cell a plan may put a place in has words to tell a picture where that is.
    assert set(maps.WHERE) == set(CELLS)


def test_only_a_map_by_its_own_name_in_its_own_story_is_ever_found(tmp_path: Path) -> None:
    name = map_file()
    folder = maps.folder(tmp_path, DEMO_ID)
    folder.mkdir(parents=True)
    (folder / name).write_bytes(MAP)
    (tmp_path / DEMO_ID / "spine.json").write_text("{}")
    assert folder == tmp_path / DEMO_ID / "map"
    assert maps.find(tmp_path, DEMO_ID, name) == folder / name
    for story, file in (
        (DEMO_ID, "spine.json"), (DEMO_ID, "../spine.json"), (DEMO_ID, name.upper()),
        (DEMO_ID, "0" * 32 + ".jpg"), (DEMO_ID, name[:-4] + ".png"), ("..", name),
        ("another-story", name), ("", name), (DEMO_ID, ""),
    ):  # fmt: skip
        assert maps.find(tmp_path, story, file) is None, (story, file)
    other = "f" * 32 + ".jpg"
    (folder / other).symlink_to(tmp_path / DEMO_ID / "spine.json")
    assert maps.find(tmp_path, DEMO_ID, other) is None  # nothing is followed out of the folder
    # Nor does a story's name lead anywhere but its own folder, even to a real map.
    plans = tmp_path / "plans"
    plans.mkdir()
    assert (plans / ".." / DEMO_ID / "map" / name).is_file()
    for story in ("../" + DEMO_ID, "..", f"x/../../{DEMO_ID}", "X", "a b", "x" * 65):
        assert maps.find(plans, story, name) is None, story


# -- what a map is asked for with ------------------------------------------------------------------


def test_a_map_is_asked_for_in_the_storys_style_place_by_place_with_nothing_written() -> None:
    laid = [(maps.WHERE[place.at], place.look) for place in places()]
    asked = map_prompt(style(), laid)
    assert asked.startswith(styles.HOUSE["ink"] + ". The palette leans to ")
    # The style, what kind of picture it is, each place where it lies, and that it is
    # lettered by nobody: a screen writes on it, and only what a player has found.
    told = [
        STORYBOOK,
        "In the very middle, a white lighthouse tower on a black rock.",
        "At the top, in the middle, a dark glass lantern room with a gallery rail.",
        "On the left, halfway down, a low stone cottage with one lit window.",
        "In the bottom left corner, a squat brick shed with an iron door.",
        "On the right, halfway down, a narrow path along the edge of a cliff.",
        "In the bottom right corner, a shingle cove with a signal fire burning.",
        UNLETTERED,
    ]
    at = [asked.index(sentence) for sentence in told]
    assert at == sorted(at) and at[0] > 0 and asked.endswith(f"{UNLETTERED} {FULL}")
    # Painted to its edges, as every picture is: a map is lit by where its places lie, and
    # a margin of its own would put each of them a little way off.
    # No place's name goes to the vendor: only how it looks.
    for place in places():
        assert place.name not in asked
    # A story with no style of its own is asked for all the same, from the map on.
    assert map_prompt("  ", laid).startswith(STORYBOOK)
    # However much a plan says of its places, what is asked stays a length the vendor takes.
    assert len(map_prompt(style(), [(maps.WHERE["top"], "x" * 400)] * 6)) <= MAX_PROMPT
    # The other three cells have their words too.
    assert maps.WHERE["top left"] == "In the top left corner"
    assert maps.WHERE["top right"] == "In the top right corner"
    assert maps.WHERE["bottom"] == "At the bottom, in the middle"


def test_the_price_list_has_a_map_and_it_is_one_of_the_cheap_pictures() -> None:
    piece = load_media().piece("map")
    assert piece is not None and piece.endpoint == KLEIN and piece.cost() == 0.008
    assert (piece.options["width"], piece.options["height"]) == (768, 768)  # square, as a map is


# -- drawing them, on the machine that wrote the plan ----------------------------------------------


def draw(
    svc: Services, vendor: Vendor, library: WorldLibrary | None = None, **kw: Any
) -> list[Any]:
    fal = Fal("k", http=vendor, clock=svc.clock)
    kw.setdefault("download", lambda url: MAP)
    kw.setdefault("say", lambda line: None)
    return make_maps(svc, library or cast_library(), fal, load_media(),
                     svc.config.home / "worlds", **kw)  # fmt: skip


def test_a_plans_map_is_drawn_once_and_kept_beside_it(svc: Services) -> None:
    spines_dir = svc.config.home / "worlds"
    vendor, said = Vendor(), []
    assert maps_wanted(cast_library(), spines_dir) == 1
    made = draw(svc, vendor, say=said.append)
    assert [(a.world_id, a.file, a.status, a.detail) for a in made] == [
        (DEMO_ID, map_file(), "made", "0 KB")
    ]
    assert (spines_dir / DEMO_ID / "map" / map_file()).read_bytes() == MAP
    assert maps_wanted(cast_library(), spines_dir) == 0
    # Asked for once, with the map's own piece, in the story's style and with no name.
    assert vendor.asked_for() == [KLEIN]
    (asked,) = vendor.prompts()
    laid = [(maps.WHERE[place.at], place.look) for place in places()]
    assert asked == map_prompt(style(), laid) and STORYBOOK in asked
    size = vendor.sent[0]["body"]["image_size"]
    assert (size["width"], size["height"]) == (768, 768)
    # Nothing of the hidden plan is said aloud or written down on the way.
    assert said == [f"{DEMO_ID}: the map drawn (0 KB)"]
    rows = svc.db.query("SELECT note, role, model, cost_usd FROM usage_ledger")
    assert [(str(r["note"]), str(r["role"]), str(r["model"])) for r in rows] == [
        (f"map: {DEMO_ID}", "map", KLEIN)
    ]
    assert svc.ledger.line("starter_content").used == pytest.approx(0.008)

    # Kept: a second go draws nothing. Drawn again only when asked to be.
    again = draw(svc, vendor, download=lambda url: b"x")
    assert [a.status for a in again] == ["kept"] and len(vendor.asked_for()) == 1
    forced = draw(svc, vendor, force=True, download=lambda url: b"\xff\xd8\xff again")
    assert [a.status for a in forced] == ["made"] and len(vendor.asked_for()) == 2
    # Another story's name asks for nothing here; this story's own does.
    assert draw(svc, vendor, force=True, only=["another-story"]) == []
    assert [a.status for a in draw(svc, vendor, force=True, only=[DEMO_ID])] == ["made"]
    # A vendor that is away leaves what was there, and says so without a place.
    kept = (spines_dir / DEMO_ID / "map" / map_file()).read_bytes()
    vendor.down = HttpError(503, "busy")
    said.clear()
    failed = draw(svc, vendor, force=True, say=said.append)
    assert [a.status for a in failed] == ["failed"]
    assert said == [f"{DEMO_ID}: the map not drawn (the picture service could not be reached)"]
    assert (spines_dir / DEMO_ID / "map" / map_file()).read_bytes() == kept
    # It can be booked to another line, as a trial is.
    vendor.down = None
    draw(svc, vendor, force=True, line="media_tests")
    assert svc.ledger.line("media_tests").used == pytest.approx(0.008)


def test_a_map_is_kept_lighter_where_the_means_are_to_hand(svc: Services) -> None:
    """The vendor's own file is heavy, and every phone that opens a story's table fetches
    it whole. A machine that can make it lighter keeps it at the same size in less."""
    pillow = pytest.importorskip("PIL.Image")
    rng = random.Random(1)
    # A picture at the vendor's size with something in every part of it, saved as heavily
    # as the vendor saves.
    drawn = pillow.new("RGB", (768, 768))
    drawn.putdata(
        [
            (x % 256, (x // 3 + rng.randrange(40)) % 256, rng.randrange(256))
            for x in range(768 * 768)
        ]
    )
    heavy = io.BytesIO()
    drawn.save(heavy, "JPEG", quality=100)
    (art,) = draw(svc, Vendor(), download=lambda url: heavy.getvalue())
    kept = (svc.config.home / "worlds" / DEMO_ID / "map" / map_file()).read_bytes()
    assert art.status == "made" and pillow.open(io.BytesIO(kept)).size == (768, 768)
    assert len(kept) < 0.7 * len(heavy.getvalue())
    # What is not a picture is kept as it came: the game is no worse for it.
    (again,) = draw(svc, Vendor(), force=True, download=lambda url: MAP)
    assert (svc.config.home / "worlds" / DEMO_ID / "map" / map_file()).read_bytes() == MAP
    assert again.status == "made"


def test_a_plan_with_no_places_or_places_not_to_be_drawn_has_no_map(svc: Services) -> None:
    spines_dir = svc.config.home / "worlds"
    # A plan written before places were asked for: there is nothing to draw, and no fault.
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.places = []
    vendor = Vendor()
    assert maps_wanted(library, spines_dir) == 0 and draw(svc, vendor, library) == []
    # Places that are not ones to draw are not sent to the vendor at all.
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.places[2].look = "im 15 btw, in a red cap"
    said: list[str] = []
    (art,) = draw(svc, vendor, library, say=said.append)
    assert (art.status, art.detail) == ("failed", "its places are not ones to draw")
    assert said == [f"{DEMO_ID}: the map not drawn (its places are not ones to draw)"]
    assert vendor.asked_for() == [] and svc.ledger.line("starter_content").used == 0


def test_drawing_the_maps_says_what_it_will_cost_and_is_silent_where_there_is_nothing_to_draw(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    off = services(tmp_path, home, clock, monkeypatch, "[maps]\ndrawn = false\n")
    try:
        vendor, said = Vendor(), []
        fal = Fal("k", http=vendor, clock=off.clock)
        drawn = draw_maps(off, cast_library(), fal, off.config.home / "worlds",
                          say=said.append, download=lambda url: MAP)  # fmt: skip
        # The maker has chosen that maps are not drawn here: none is, and nothing is said.
        assert drawn == (0, 0) and said == [] and vendor.asked_for() == []
    finally:
        off.close()

    svc = services(tmp_path, home, clock, monkeypatch)
    try:
        vendor, said = Vendor(), []
        fal = Fal("k", http=vendor, clock=svc.clock)
        args = (svc, cast_library(), fal, svc.config.home / "worlds")
        assert draw_maps(*args, say=said.append, download=lambda url: MAP) == (1, 0)
        assert said == [
            "\nDrawing the stories' maps (1 map, about 1 cent). Each is lit in the app as its "
            "places are reached...",
            "  1 drawn.",
        ]
        said.clear()
        assert draw_maps(*args, say=said.append) == (0, 0) and said == []  # it is there
        # One that cannot be drawn today is said, with when it is tried again.
        for file in maps.folder(svc.config.home / "worlds", DEMO_ID).iterdir():
            file.unlink()
        vendor.down = HttpError(503, "busy")
        assert draw_maps(*args, say=said.append, download=lambda url: MAP) == (0, 1)
        assert said[-1] == (
            "  0 drawn, 1 not: the picture service could not be reached. The next update "
            "tries again; `paracosm worlds art --maps` does it now."
        )
    finally:
        svc.close()


def test_the_checker_says_whether_the_stories_have_their_maps(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin import doctor as doctoring

    def said(svc: Services, env: dict[str, str]) -> dict[str, str]:
        checks = doctoring.Doctor(svc, cast_library(), env=env).run()
        return {c.name: f"{c.status} {c.detail}" for c in checks}

    svc = services(tmp_path, home, clock, monkeypatch)
    try:
        assert "maps" not in said(svc, {})  # no picture key: that much is said already
        assert said(svc, {"FAL_KEY": "k"})["maps"] == (
            "WARN 1 of the stories has no map yet. `paracosm worlds art --maps` draws them "
            "(about a cent each)"
        )
        draw(svc, Vendor())
        assert said(svc, {"FAL_KEY": "k"})["maps"] == (
            "PASS every story whose plan lists its places has its map"
        )
        # A checker that was handed no stories says nothing of their maps.
        bare = doctoring.Doctor(svc, None, env={"FAL_KEY": "k"}).run()
        assert "maps" not in {check.name for check in bare}
    finally:
        svc.close()
    off = services(tmp_path, home, clock, monkeypatch, "[maps]\ndrawn = false\n")
    try:
        assert (
            said(off, {"FAL_KEY": "k"})["maps"] == "PASS of the stories' places: off (maps.drawn)"
        )
    finally:
        off.close()


def test_the_art_command_has_a_word_for_the_maps_alone(
    svc: Services, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin import cli

    where = ["--config", str(svc.config.home.parent / "paracosm.toml"),
             "--home", str(svc.config.home)]  # fmt: skip
    monkeypatch.delenv("FAL_KEY", raising=False)
    assert cli.main([*where, "worlds", "art", "--maps"]) == 2  # it is a picture: it needs the key
    assert "FAL_KEY is not set" in capsys.readouterr().err

    # With the key it draws the maps of this machine's plans, and none of the pictures a
    # story ships with: those are the maker's to draw once, and are asked for by themselves.
    asked: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setenv("FAL_KEY", "k")
    monkeypatch.setattr(cli, "load_library", lambda svc: cast_library())
    import paracosm.tools.starterart as art

    for name in ("make_maps", "make_people_faces", "make_starter_art"):
        monkeypatch.setattr(art, name, lambda *a, _name=name, **kw: asked.append((_name, kw)) or [])
    assert cli.main([*where, "worlds", "art", "--maps", "--force", DEMO_ID]) == 0
    assert [(name, kw["only"], kw["force"], kw["line"]) for name, kw in asked] == [
        ("make_maps", [DEMO_ID], True, "starter_content")
    ]
    asked.clear()
    assert cli.main([*where, "worlds", "art", "--maps", "--people"]) == 0
    assert [name for name, _ in asked] == ["make_maps", "make_people_faces"]
    asked.clear()
    assert cli.main([*where, "worlds", "art"]) == 0  # no word: what a story ships with
    assert [name for name, _ in asked] == ["make_starter_art"]


def test_turning_media_on_draws_the_faces_and_then_the_maps_that_were_waiting_for_a_key(
    svc: Services, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin import cli

    class Works:
        """A picture vendor that takes the key and makes the one test picture."""

        def __init__(self, key: str) -> None:
            self.key = key

        def run(self, endpoint: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
            return {}

    import paracosm.tools.starterart as art

    drew: list[tuple[str, str, Path]] = []
    for name in ("draw_people", "draw_maps"):
        monkeypatch.setattr(
            art, name,
            lambda svc, library, fal, spines, _name=name, **kw: (
                drew.append((_name, fal.key, spines)) or (0, 0)
            ),
        )  # fmt: skip
    monkeypatch.setattr(cli, "Fal", Works)
    monkeypatch.setenv("FAL_KEY", "fal-secret")
    monkeypatch.delenv("PARACOSM_KEYS_FILE", raising=False)
    where = ["--config", str(svc.config.home.parent / "paracosm.toml"),
             "--home", str(svc.config.home)]  # fmt: skip
    assert cli.main([*where, "media", "on"]) == 0
    said = capsys.readouterr().out
    assert "The key works." in said and "Media is on." in said and "fal-secret" not in said
    spines = svc.config.home / "worlds"
    assert drew == [("draw_people", "fal-secret", spines), ("draw_maps", "fal-secret", spines)]


def test_whether_maps_are_drawn_is_one_setting() -> None:
    assert build_config({}).maps_drawn is True
    assert build_config({"maps": {"drawn": False}}).maps_drawn is False
    assert build_config({"maps": {"drawn": True}}).maps_drawn is True
    for wrong in ("off", "", 0, 1, "false"):
        with pytest.raises(ConfigError, match="maps.drawn"):
            build_config({"maps": {"drawn": wrong}})
    # It is in the list `paracosm set` shows, with what each value does, and one line of
    # the settings file changes it.
    assert "false: none" in known()["maps.drawn"] and "true: drawn" in known()["maps.drawn"]
    changed = change('[access]\nmode = "open"\n', "maps.drawn", "false")
    assert changed.endswith("[maps]\ndrawn = false\n")


# -- a story being played: what a screen is told ---------------------------------------------------


@pytest.fixture
def cast(svc: Services, tmp_path: Path) -> Iterator[Cast]:
    made = Cast(svc, tmp_path)
    yield made
    made.api.stop()


def told_of(cast: Cast) -> dict[str, Any]:
    found: dict[str, Any] = cast.table()["story"]["map"]
    return found


def test_a_storys_map_is_told_as_marks_named_only_where_the_story_has_been(cast: Cast) -> None:
    opened = cast.begin()
    told = told_of(cast)
    here = cast.table()["story"]["here"]
    assert (told["found"], told["of"], told["words"]) == (1, 6, "1 of 6 places found")
    assert told["here"] == f"You are here: {here}" and here
    # Where each lies is from its plan's cell: a share of the picture's width and height.
    assert [(place["x"], place["y"]) for place in told["places"]] == LAID
    # A story opens in the first of its places: found, named, and where it is. The rest
    # are marks: that there is somewhere there is all that is said of them.
    assert told["places"][0] == {
        "x": 0.5, "y": 0.5, "found": True, "name": "The lighthouse stair", "here": True,
    }  # fmt: skip
    for place, (x, y) in zip(told["places"][1:], LAID[1:], strict=True):
        assert place == {"x": x, "y": y, "found": False}
    seen = json.dumps([cast.table(), cast.feed(), opened])
    for hidden in places()[1:]:
        assert hidden.name not in seen, hidden.name
    for hidden in places():
        assert hidden.look not in seen, hidden.look  # how a place looks is the picture's alone

    # The move is a climb to the lamp room, and it works: the story has come there.
    scene = cast.move(opened)
    assert scene["place"] == "The lamp room"
    told = told_of(cast)
    assert (told["found"], told["words"]) == (2, "2 of 6 places found")
    assert told["here"] == "You are here: The lamp room"
    assert told["places"][1] == {
        "x": 0.5, "y": 0.1667, "found": True, "name": "The lamp room", "here": True,
    }  # fmt: skip
    # Where it was is still found, and is no longer where it is.
    assert told["places"][0] == {
        "x": 0.5, "y": 0.5, "found": True, "name": "The lighthouse stair", "here": False,
    }  # fmt: skip
    assert [place["found"] for place in told["places"]] == [True, True, False, False, False, False]


def test_a_map_drawn_on_this_machine_is_shown_to_whoever_plays_its_story(cast: Cast) -> None:
    address = f"/v1/map/{DEMO_ID}/{cast.map_file}"
    cast.begin()
    # A Visitor's story has it: the machine drew it once, and showing it costs nothing.
    assert told_of(cast)["art"] == address
    # The address is the secret: whoever was sent it needs no sign-in, and the same
    # address is always the same picture.
    anyone = Client(cast.api.port)
    status, data = anyone.call("GET", address, raw=True)
    assert status == 200 and data == MAP
    assert anyone.headers["Content-Type"] == "image/jpeg"
    assert anyone.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    for path in (
        f"/v1/map/{DEMO_ID}/{'0' * 32}.jpg", f"/v1/map/{DEMO_ID}/spine.json",
        f"/v1/map/{DEMO_ID}/..%2Fspine.json", f"/v1/map/nowhere/{cast.map_file}",
        f"/v1/map/{DEMO_ID}", "/v1/map",
    ):  # fmt: skip
        assert anyone.call("GET", path)[0] == 404, path
    assert anyone.call("POST", address)[0] in (404, 405)
    # Nothing is drawn for this story, whatever its player's plan: the machine's map is
    # the story's map, and nothing is counted against anyone.
    cast.plan("resident")
    cast.move(cast.app.tap(cast.feed()["turns"][-1]["reply"])["reply"])
    assert maps_asked(cast) == [] and not [kind for kind, _ in cast.rows() if kind == "map"]
    assert told_of(cast)["art"] == address


def test_before_there_is_a_story_or_a_plan_there_is_no_map_and_nothing_is_asked_for(
    cast: Cast,
) -> None:
    front, studio = cast.front, cast.studio
    assert front.story_map(None) is None  # nobody's table
    cast.app.turn("start")  # the shelf: a table, and no story at it yet
    found = cast.svc.identities.find_table("app", cast.install)
    assert found is not None and front.story_map(found) is None
    cast.plan("resident")
    opened = cast.begin()
    assert told_of(cast)["found"] == 1
    with TableStore(cast.svc.config.home, found.id, cast.svc.clock) as store:
        campaign = store.campaign()
        assert campaign is not None
        state = load_state(campaign.state)
        # A story a player described is begun before its plan is written: until the plan
        # is there, nothing can be asked for, and nothing is.
        assert studio.after_places(None, state, campaign.id, None) == []
        assert maps.ASKED not in state.notes
        # A scene that names nowhere says nothing of where the story is.
        state.scene.location = ""
        store.save_state(campaign.id, dump_state(state))
        assert told_of(cast)["here"] == "" and told_of(cast)["found"] == 1
        store.save_spine(campaign.id, {})
    assert cast.table()["story"]["map"] is None and opened["place"]


def test_a_story_whose_plan_lists_no_places_has_no_map_and_plays_as_it_did(
    svc: Services, tmp_path: Path
) -> None:
    """A story begun on a plan written before places were asked for."""
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.places = []
    cast = Cast(svc, tmp_path, library=library, drawn_map=False)
    try:
        cast.plan("worldbuilder")
        scene = cast.move(cast.begin())
        story = cast.table()["story"]
        assert story["map"] is None
        # The places it has been are still listed, as they always were.
        assert story["places"][-1] == story["here"] == scene["place"] == "The lamp room"
        assert not [kind for kind, _ in cast.rows() if kind == "map"]  # and none is asked for
    finally:
        cast.api.stop()


def test_where_maps_are_not_drawn_none_is_shown_and_the_marks_are_still_told(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = services(tmp_path, home, clock, monkeypatch, "[maps]\ndrawn = false\n")
    cast = Cast(svc, tmp_path)  # the map is on the machine, from when maps were drawn
    try:
        cast.plan("worldbuilder")
        cast.move(cast.begin())
        told = told_of(cast)
        assert told["art"] == "" and told["words"] == "2 of 6 places found"
        assert [place["found"] for place in told["places"]][:2] == [True, True]
        # Off is off: the picture is not handed over even to someone who kept its address.
        assert cast.app.call("GET", f"/v1/map/{DEMO_ID}/{cast.map_file}")[0] == 404
        assert ("map", "sent") not in cast.rows()
    finally:
        cast.api.stop()
        svc.close()


# -- a map that is one story's own -----------------------------------------------------------------


@pytest.fixture
def bare(svc: Services, tmp_path: Path) -> Iterator[Cast]:
    """A machine that drew no map of the story: one whose plans were written with no
    picture key, or a story a player described, whose plan is nobody's but its own."""
    made = Cast(svc, tmp_path, drawn_map=False)
    yield made
    made.api.stop()


def quietly(cast: Cast) -> dict[str, Any]:
    """Begin a story with its pictures turned down, so that its map is the one picture."""
    opened = cast.begin()
    cast.app.turn("text", text="ooc: fewer pictures")
    cast.settle()
    cast.vendor.sent.clear()
    return opened


def maps_asked(cast: Cast) -> list[str]:
    return [asked for asked in cast.vendor.prompts() if STORYBOOK in asked]


def test_on_a_plan_with_pictures_a_storys_map_is_drawn_once_and_kept_beside_it(bare: Cast) -> None:
    bare.plan("resident")  # a plan with pictures, and not one that keeps characters
    opened = quietly(bare)
    assert told_of(bare)["art"] == ""  # nothing yet: a story opens before anything is drawn
    before = bare.pictures_left()
    bare.move(opened)

    # Asked for once, as an update asks: the story's style, its places, and no name.
    laid = [(maps.WHERE[place.at], place.look) for place in places()]
    assert maps_asked(bare) == [map_prompt(style(), laid)]
    assert bare.vendor.asked_for() == [KLEIN]
    size = bare.vendor.sent[0]["body"]["image_size"]
    assert (size["width"], size["height"]) == (768, 768)  # square, as an update's is
    assert ("map", "sent") in bare.rows() and bare.pictures_left() == before - 1
    rows = bare.svc.db.query(
        "SELECT role, player_id, cost_usd FROM usage_ledger WHERE role = 'map'"
    )
    assert [(str(r["player_id"]), float(r["cost_usd"])) for r in rows] == [(bare.player, 0.008)]

    # It is kept beside the story, and shown from there to its player and nobody else.
    address = told_of(bare)["art"]
    assert address.startswith(f"/v1/kept/{bare.story()}/") and address.endswith(".jpg")
    status, data = bare.app.call("GET", address, raw=True)
    assert status == 200 and data.startswith(b"\xff\xd8\xff\xe0 a picture made at ")
    assert Client(bare.api.port).call("GET", address)[0] == 401
    other = Client(bare.api.port)
    other.sign_in()
    assert other.call("GET", address)[0] == 404
    # The marks are as they are for any story.
    assert told_of(bare)["words"] == "2 of 6 places found"

    # Once: the story goes on, and no second map is asked for.
    bare.move(bare.app.tap(bare.feed()["turns"][-1]["reply"])["reply"])
    assert len(maps_asked(bare)) == 1 and bare.rows().count(("map", "sent")) == 1
    assert told_of(bare)["art"] == address
    # A screen is never sent the address of a picture that is no longer kept.
    found = bare.svc.identities.find_table("app", bare.install)
    assert found is not None
    kept = mediastore.find(bare.svc.config.home, found.id, bare.story(), address.rsplit("/", 1)[1])
    assert kept is not None
    kept.unlink()
    assert told_of(bare)["art"] == "" and told_of(bare)["words"] == "2 of 6 places found"


def test_a_map_job_that_runs_twice_draws_once_counts_once_and_keeps_once(bare: Cast) -> None:
    bare.plan("resident")
    fetched: list[str] = []

    def fetch(url: str, **kw: Any) -> tuple[bytes, str]:
        fetched.append(url)
        return picture_at(url), "image/jpeg"

    bare.studio.fetch = fetch
    opened = quietly(bare)
    fetched.clear()
    bare.move(opened)
    assert len(fetched) == 1
    before = (len(bare.vendor.sent), bare.pictures_left(), told_of(bare)["art"], fetched[:])
    row = bare.svc.db.query_one("SELECT * FROM jobs WHERE kind = ?", (MAP_JOB,))
    assert row is not None
    payload = json.loads(row["payload"])
    assert payload["kind"] == "map" and payload["player"] == bare.player
    assert payload["places"] == [[place.at, place.look] for place in places()]
    job = Job(id=row["id"], kind=MAP_JOB, table_id=row["table_id"], payload=payload,
              priority=5, attempts=1)  # fmt: skip
    bare.studio.map_job(job)
    bare.studio.map_job(job)
    # Not drawn, not counted, and not so much as fetched again: it is done.
    after = (len(bare.vendor.sent), bare.pictures_left(), told_of(bare)["art"], fetched[:])
    assert after == before


def test_a_map_job_with_nothing_to_draw_from_is_put_down_and_costs_nothing(bare: Cast) -> None:
    bare.plan("resident")
    opened = quietly(bare)
    found = bare.svc.identities.find_table("app", bare.install)
    assert found is not None
    laid = [[place.at, place.look] for place in places()]
    for n, payload in enumerate(
        (
            {"campaign": bare.story(), "style": style(), "places": []},
            {"campaign": bare.story(), "style": style(), "places": "the lamp room"},
            {"campaign": bare.story(), "style": style(), "places": laid[:2]},
            # A cell there is not, and a place with no look, are not places to draw.
            {"campaign": bare.story(), "style": style(),
             "places": [["north", "a tower"], ["top", "  "], *laid[:2]]},
            {"campaign": "", "style": style(), "places": laid},
        )
    ):  # fmt: skip
        job = Job(id=f"job_nothing_{n}", kind=MAP_JOB, table_id=found.id,
                  payload={**payload, "player": bare.player, "kind": "map"}, priority=5,
                  attempts=1)  # fmt: skip
        bare.studio.map_job(job)
        row = bare.svc.db.query_one("SELECT status, detail FROM media WHERE id = ?", (job.id,))
        assert row is not None and (row["status"], row["detail"]) == ("skipped", "nothing to draw")
    assert bare.vendor.sent == [] and told_of(bare)["art"] == ""
    # Three places with a look and a cell are enough, and are drawn in the order given.
    job = Job(id="job_three", kind=MAP_JOB, table_id=found.id, priority=5, attempts=1,
              payload={"campaign": bare.story(), "style": style(), "player": bare.player,
                       "kind": "map", "places": [["north", "a tower"], *laid[:3]]})  # fmt: skip
    bare.studio.map_job(job)
    (asked,) = maps_asked(bare)
    assert asked == map_prompt(style(), [(maps.WHERE[at], look) for at, look in laid[:3]])
    assert told_of(bare)["art"].startswith(f"/v1/kept/{bare.story()}/")
    assert opened["place"]


def test_a_plan_with_a_place_where_no_cell_is_has_no_map_and_the_table_still_opens(
    svc: Services, tmp_path: Path
) -> None:
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.places[1].at = "north"
    cast = Cast(svc, tmp_path, library=library, drawn_map=False)
    try:
        cast.plan("resident")
        cast.move(quietly(cast))
        story = cast.table()["story"]
        assert story["map"] is None and story["here"] == "The lamp room"
        assert maps_asked(cast) == [] and not [kind for kind, _ in cast.rows() if kind == "map"]
    finally:
        cast.api.stop()


def test_a_map_made_but_not_yet_kept_is_kept_without_being_drawn_again(bare: Cast) -> None:
    bare.plan("resident")
    opened = quietly(bare)
    kept_from: list[str] = []

    def away(url: str, **kw: Any) -> tuple[bytes, str]:
        kept_from.append(url)
        raise HttpError(503, "busy")

    bare.studio.fetch = away
    before = bare.pictures_left()
    bare.move(opened)
    # Drawn and paid for, and the copy could not be made: it is not shown, and says so.
    # The player has nothing to show for it, and it is not one of their pictures spent.
    assert ("map", "failed") in bare.rows() and told_of(bare)["art"] == "" and kept_from
    asked, left = len(bare.vendor.sent), bare.pictures_left()
    assert left == before
    row = bare.svc.db.query_one("SELECT * FROM jobs WHERE kind = ?", (MAP_JOB,))
    assert row is not None
    bare.svc.db.execute("UPDATE media SET status = 'made' WHERE id = ?", (row["id"],))
    bare.studio.fetch = lambda url, **kw: (picture_at(url), "image/jpeg")
    bare.studio.map_job(
        Job(id=row["id"], kind=MAP_JOB, table_id=row["table_id"],
            payload=json.loads(row["payload"]), priority=5, attempts=2)
    )  # fmt: skip
    # Tried again, it is fetched from where it was made: nothing is drawn twice, and it
    # is counted now that there is a map to show for it.
    assert (len(bare.vendor.sent), bare.pictures_left()) == (asked, left - 1)
    assert told_of(bare)["art"].startswith(f"/v1/kept/{bare.story()}/")


def test_who_gets_a_map_of_their_own_story_and_who_does_not(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One story on a machine with no map of it, played each way: a map is drawn for a
    plan with pictures, and for nobody else."""

    def played(plan: str = "resident", extra: str = "", *, key: bool = True, before: Any = None,
               words: str = "") -> tuple[int, list[str], bool]:  # fmt: skip
        svc = services(tmp_path, home, clock, monkeypatch, extra)
        cast = Cast(svc, tmp_path, key=key, drawn_map=False)
        try:
            if plan:
                cast.plan(plan)
            if before is not None:
                before(cast)
            opened = quietly(cast)
            if words:
                cast.app.turn("text", text=words)
                cast.settle()
            cast.move(opened)
            # How often the vendor was asked for a map, what became of each map begun,
            # and whether the story's screen has a picture to show.
            return (len(maps_asked(cast)), [how for kind, how in cast.rows() if kind == "map"],
                    bool(told_of(cast)["art"]))  # fmt: skip
        finally:
            cast.api.stop()
            # Each way is played on a machine like the first: nothing of one is left for
            # the next (a switch is the machine's, and outlives the game that set it).
            svc.switches.set("media_paused", False)
            svc.db.execute("DELETE FROM media")
            svc.db.execute("DELETE FROM jobs")
            svc.close()

    drawn: tuple[int, list[str], bool] = (1, ["sent"], True)
    none: tuple[int, list[str], bool] = (0, [], False)  # nothing was so much as begun
    assert played("resident") == drawn
    assert played("worldbuilder") == drawn
    # A Visitor's story is told its marks, and no picture is drawn for it.
    assert played("") == none
    # The maker has said maps are not drawn here; the game has no picture key; media is
    # paused; the player has turned pictures off.
    assert played(extra="[maps]\ndrawn = false\n") == none
    assert played(key=False) == none
    assert played(before=lambda cast: cast.svc.switches.set("media_paused", True)) == none
    assert played(words="ooc: no pictures") == none
    # The plan's pictures are spent for the month: a map is one of them.
    spent = played(before=lambda cast: cast.bench.engine.record_use(
        cast.player, "pictures", 120, "test:spent"))  # fmt: skip
    assert spent == none
    # And at a table nobody here could show a picture to (a terminal's), none is made.
    assert played(before=lambda cast: cast.studio.shows.clear()) == none


def test_places_that_are_not_ones_to_draw_are_not_drawn_for_a_story_either(
    svc: Services, tmp_path: Path
) -> None:
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.places[2].look = "im 15 btw, in a red cap"
    cast = Cast(svc, tmp_path, library=library, drawn_map=False)
    try:
        cast.plan("resident")
        opened = quietly(cast)
        before = cast.pictures_left()
        cast.move(opened)
        assert ("map", "failed") in cast.rows() and ("map", "sent") not in cast.rows()
        assert maps_asked(cast) == [] and cast.pictures_left() == before
        assert svc.events.count("media.refused") == 1
        told = told_of(cast)
        assert told["art"] == "" and told["words"] == "2 of 6 places found"  # the marks stand
    finally:
        cast.api.stop()


def test_a_vendor_that_is_away_costs_a_story_its_map_and_nothing_else(bare: Cast) -> None:
    bare.plan("resident")
    opened = quietly(bare)
    before = bare.pictures_left()
    bare.vendor.down = HttpError(503, "busy")
    scene = bare.move(opened)
    assert scene["place"] == "The lamp room"  # the story is no worse for it
    assert ("map", "failed") in bare.rows() and bare.pictures_left() == before
    assert told_of(bare)["art"] == "" and told_of(bare)["words"] == "2 of 6 places found"
    # A story asks for its map once: it is not asked for at every scene after.
    bare.vendor.down = None
    bare.vendor.sent.clear()
    bare.move(bare.app.tap(bare.feed()["turns"][-1]["reply"])["reply"])
    assert maps_asked(bare) == []


def test_at_a_table_of_several_the_hosts_plan_draws_the_storys_map(
    svc: Services, tmp_path: Path
) -> None:
    from test_media import ALICE, BOB, Table
    from test_party import GROUP, press

    table = Table(svc, tmp_path)
    for file in maps.folder(svc.config.home / "worlds", DEMO_ID).iterdir():
        file.unlink()  # nothing was drawn on this machine: the map is this story's to draw
    table.studio.fetch = lambda url, **kw: (picture_at(url), "image/jpeg")
    bench = table.bench
    bench.tg.add_group(GROUP, "The table")
    table.plan(ALICE, "resident")  # the host's plan has pictures; Bob has no plan
    bench.say(GROUP, ALICE, "/start")
    bench.tap(GROUP, ALICE, 0)
    bench.say(GROUP, BOB, "/join")
    press(bench, ALICE, "Begin the story")
    bench.say(GROUP, ALICE, "ooc: fewer pictures")
    table.vendor.sent.clear()
    for user in (ALICE, BOB):  # a round: each of them moves
        bench.tap(GROUP, user, 0)
    bench.pump()
    assert len([asked for asked in table.vendor.prompts() if STORYBOOK in asked]) == 1
    assert ("map", "sent") in table.rows()
    host = svc.identities.player_for("telegram", ALICE)
    rows = svc.db.query("SELECT player_id FROM usage_ledger WHERE role = 'map'")
    assert [str(row["player_id"]) for row in rows] == [host.id]
    # It is kept beside the group's own story, for the page that shows its table.
    found = svc.identities.find_table("telegram", GROUP)
    assert found is not None
    with TableStore(svc.config.home, found.id, svc.clock) as store:
        campaign = store.campaign()
        assert campaign is not None
        assert store.meta_get(f"{maps.KEPT_KEY}{campaign.id}")
    # A chat is sent nothing of it.
    assert "map" not in bench.tg.everything_shown(GROUP).lower().replace("🗺 map, sheet", "")
