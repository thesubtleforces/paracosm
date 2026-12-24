"""The faces of the people a story's hero meets: drawn on this machine from each plan's own
words, kept beside the plan, and shown only once a story has introduced the person."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import make_bench
from paracosm.admin.settings import change, known
from paracosm.api.front import AppFrontend
from paracosm.api.server import ApiServer
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config, load_config
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.models import Met, dump_state, load_state
from paracosm.game.narrator import (
    SceneDraft,
    in_order_met,
    looks_of_met,
    planned,
    remember_people,
)
from paracosm.game.spine import SpinePerson
from paracosm.game.worlds import WorldLibrary, new_campaign_state
from paracosm.llm.base import FakeLLM
from paracosm.llm.fakes import fake_narrator, fake_planner, fake_referee
from paracosm.media import faces, maps, styles
from paracosm.media.config import load_media
from paracosm.media.fal import Fal
from paracosm.media.studio import Studio
from paracosm.net import HttpError
from paracosm.paths import PROMPTS_DIR
from paracosm.store.tables import TableStore
from paracosm.tools.starterart import draw_people, make_people_faces, people_wanted
from test_api import TOKEN, Client
from test_kept import picture_at
from test_media import Vendor

ORLA, BRAM = "Orla Venn", "Bram Holt"
ORLA_LOOK = "a tall woman of fifty in a grey travelling cloak, ink on her fingers"
BRAM_LOOK = "a thin man of twenty in a patched coat, a scar through one eyebrow"
ORLA_WHO = "the keeper of the light, ink on her fingers"
PORTRAIT = "blackforestlabs/flux-3/klein/text-to-image"
CLOSE = (
    "A bust portrait, from the chest up, seen from the front and centred. The figure is small "
    "in the frame: the head takes up about a third of the picture's height, with a wide band "
    "of plain background above the hair and at both sides"
)
FACE = b"\xff\xd8\xff\xe0 a face"
MAP = b"\xff\xd8\xff\xe0 a map"


def cast_library() -> WorldLibrary:
    """The demo story with two people in its plan, each with a look."""
    spine = demo_spine()
    spine.people = [
        SpinePerson(ORLA, "the keeper of the light", "To keep her brother out of it.", ORLA_LOOK),
        SpinePerson(BRAM, "the one she is protecting", "To be left alone.", BRAM_LOOK),
    ]
    library = WorldLibrary()
    library.add(demo_world(), spine)
    return library


def face_of(look: str) -> str:
    return faces.face_name(demo_world().style, look)


# -- a face's name, and where it is kept -----------------------------------------------------------


def test_a_face_is_named_from_what_it_was_drawn_from_and_from_nothing_a_player_is_shown() -> None:
    name = faces.face_name("ink and wash, cold blues", ORLA_LOOK)
    assert faces.NAME_RE.fullmatch(name) and len(name) == 36
    # The same words are the same face, however they were spaced; other words are another.
    assert faces.face_name("ink  and wash,\ncold blues", f"  {ORLA_LOOK} ") == name
    assert faces.face_name("ink and wash, cold blues", BRAM_LOOK) != name
    assert faces.face_name("gouache, warm ochres", ORLA_LOOK) != name
    # Nobody's name goes into it: a name is what a player learns, and a look is not.
    assert "orla" not in name


def test_only_a_face_by_its_own_name_in_its_own_story_is_ever_found(tmp_path: Path) -> None:
    name = face_of(ORLA_LOOK)
    folder = faces.folder(tmp_path, DEMO_ID)
    folder.mkdir(parents=True)
    (folder / name).write_bytes(FACE)
    (tmp_path / DEMO_ID / "spine.json").write_text("{}")
    assert faces.find(tmp_path, DEMO_ID, name) == folder / name
    for story, file in (
        (DEMO_ID, "spine.json"), (DEMO_ID, "../spine.json"), (DEMO_ID, name.upper()),
        (DEMO_ID, "0" * 32 + ".jpg"), (DEMO_ID, name[:-4] + ".png"), ("..", name),
        ("another-story", name), ("", name), (DEMO_ID, ""),
    ):  # fmt: skip
        assert faces.find(tmp_path, story, file) is None, (story, file)
    other = "f" * 32 + ".jpg"
    (folder / other).symlink_to(tmp_path / DEMO_ID / "spine.json")
    assert faces.find(tmp_path, DEMO_ID, other) is None  # nothing is followed out of the folder
    # Nor does a story's name lead anywhere but its own folder, even to a real face.
    plans = tmp_path / "plans"
    plans.mkdir()
    elsewhere = faces.folder(tmp_path / "elsewhere", "x")
    elsewhere.mkdir(parents=True)
    (elsewhere / name).write_bytes(FACE)
    for story in ("../elsewhere/x", "..", "x/../x", "X", "a b", "x" * 65):
        assert faces.find(plans, story, name) is None, story
    assert faces.find(tmp_path / "elsewhere", "x", name) is not None


def test_the_app_enlarges_a_face_by_the_games_own_number() -> None:
    """A face is kept as it was drawn, margin and all, on a machine that may have nothing
    to trim it with: whoever shows it enlarges it past the margin, by one agreed number."""
    app = Path(__file__).resolve().parents[2] / "app" / "src" / "components" / "people.tsx"
    assert f"export const FACE_ZOOM = {faces.ZOOM};" in app.read_text(encoding="utf-8")
    assert 1.1 < faces.ZOOM < 1.3


def test_the_plan_writer_is_asked_how_each_person_looks_and_to_give_nothing_away() -> None:
    asked = (PROMPTS_DIR / "planner.md").read_text(encoding="utf-8")
    for phrase in (
        'and a "look"',
        'begins "a" or "an"',
        "Their face is drawn from it, and every scene describes them by it",
        "Only what is seen: no name, nothing of what they want, nothing they are hiding",
        # Found by drawing 23 of them: a "kettle helm" came back as a hard hat, and "a
        # youth of seventeen" as a child of ten.
        "say what a thing is made of and of what kind it is",
        "Anyone of sixteen or more is called a man or a woman, with their age",
    ):
        assert phrase in asked, phrase


# -- who a story has met, where, and how they look -------------------------------------------------


def test_where_someone_was_met_is_kept_with_them_and_goes_when_they_are_forgotten() -> None:
    library = cast_library()
    world, spine = library.all()[0], library.spine(DEMO_ID)
    assert spine is not None
    state = new_campaign_state(world, spine, player_id="pl_test")
    state.scene.location, state.chapter = "The lamp room", 1

    def introduce(*people: tuple[str, str]) -> None:
        nonlocal state
        scene = SceneDraft(narration="", location="", situation="", journal="", choices=[],
                           people=list(people))  # fmt: skip
        remember_people(state, scene, spine)
        # As a turn does: what is saved keeps no order of its own.
        state = load_state(json.loads(json.dumps(dump_state(state), sort_keys=True)))

    introduce(("Zed Marsh", "a lamplighter with a limp"))
    introduce((ORLA, ORLA_WHO))
    assert state.people == {ORLA: ORLA_WHO, "Zed Marsh": "a lamplighter with a limp"}
    assert state.met_at[ORLA] == Met(place="The lamp room", chapter=2, order=2)
    assert in_order_met(state) == ["Zed Marsh", ORLA]  # as met, not as the alphabet has them
    state.scene.location = "The harbour"
    introduce((ORLA, "someone else entirely"))  # met once: where and who they were stands
    assert state.met_at[ORLA].place == "The lamp room" and state.people[ORLA] == ORLA_WHO

    # A story keeps as many as it can use. When there is one too many it is the earliest
    # met who goes, whole; and never one of the plan's own people.
    for n in range(20):
        introduce((f"Extra {n}", "a passer-by"))
    assert ORLA in state.people and set(state.met_at) == set(state.people)
    assert len(state.people) == 14 and "Zed Marsh" not in state.people
    assert [name for name in in_order_met(state) if name != ORLA] == [
        f"Extra {n}" for n in range(7, 20)
    ]

    # How those met look, by the name the story knows them by; and nobody not met.
    assert planned("Orla", spine) is spine.people[0] and planned("Extra 3", spine) is None
    assert looks_of_met(state.people, spine) == {ORLA: ORLA_LOOK}
    assert BRAM_LOOK not in json.dumps(looks_of_met(state.people, spine))
    assert looks_of_met(state.people, None) == {}


# -- drawing them, on the machine that wrote the plan ----------------------------------------------


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    made = services(tmp_path, home, clock, monkeypatch)
    yield made
    made.close()


def services(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    extra: str = "",
) -> Services:  # fmt: skip
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\npages = ""\n'
        f"new_installs_per_address = 0\n{extra}"
    )
    made = build_services(load_config(path, home=home), clock)
    made.switches.set("app_devices", True)
    return made


def draw(svc: Services, vendor: Vendor, **kw: Any) -> list[Any]:
    fal = Fal("k", http=vendor, clock=svc.clock)
    kw.setdefault("download", lambda url: FACE)
    kw.setdefault("say", lambda line: None)
    return make_people_faces(svc, cast_library(), fal, load_media(), svc.config.home / "worlds",
                             **kw)  # fmt: skip


def test_the_people_of_a_plan_are_drawn_once_and_kept_beside_it(svc: Services) -> None:
    spines_dir = svc.config.home / "worlds"
    vendor, said = Vendor(), []
    assert people_wanted(cast_library(), spines_dir) == 2
    made = draw(svc, vendor, say=said.append)
    assert [(a.world_id, a.file, a.status) for a in made] == [
        (DEMO_ID, face_of(ORLA_LOOK), "made"), (DEMO_ID, face_of(BRAM_LOOK), "made"),
    ]  # fmt: skip
    for look in (ORLA_LOOK, BRAM_LOOK):
        assert (spines_dir / DEMO_ID / "faces" / face_of(look)).read_bytes() == FACE
    assert people_wanted(cast_library(), spines_dir) == 0

    # Asked for in the story's own style, close, from the look and never from a name. Nothing
    # is claimed of anyone's age: someone a hero meets may be any age, and their look says.
    assert vendor.asked_for() == [PORTRAIT, PORTRAIT]
    orla, bram = vendor.prompts()
    for asked, look in ((orla, ORLA_LOOK), (bram, BRAM_LOOK)):
        assert asked.startswith(styles.HOUSE["ink"] + ". The palette leans to ")
        assert f"{CLOSE}: {look}." in asked
        assert "of an adult" not in asked and "No text, no lettering" in asked
        assert "Orla" not in asked and "Bram" not in asked
    # Nothing of the hidden plan is said aloud or written down on the way.
    assert said == [f"{DEMO_ID}, person 1: drawn (0 KB)", f"{DEMO_ID}, person 2: drawn (0 KB)"]
    notes = [str(row["note"]) for row in svc.db.query("SELECT note FROM usage_ledger")]
    assert notes == [f"face: {DEMO_ID}, person 1", f"face: {DEMO_ID}, person 2"]
    assert svc.ledger.line("starter_content").used == pytest.approx(2 * 0.008)

    # Kept: a second go draws nothing. Drawn again only when asked to be.
    again = draw(svc, vendor, download=lambda url: b"x")
    assert [a.status for a in again] == ["kept", "kept"] and len(vendor.asked_for()) == 2
    forced = draw(svc, vendor, force=True, download=lambda url: b"\xff\xd8\xff again")
    assert [a.status for a in forced] == ["made", "made"] and len(vendor.asked_for()) == 4
    # A vendor that is away leaves what was there, and says so without a name.
    vendor.down = HttpError(503, "busy")
    said.clear()
    failed = draw(svc, vendor, force=True, say=said.append)
    assert [a.status for a in failed] == ["failed", "failed"]
    assert said[0] == f"{DEMO_ID}, person 1: not drawn (the picture service could not be reached)"
    assert (spines_dir / DEMO_ID / "faces" / face_of(ORLA_LOOK)).read_bytes().endswith(b"again")


def test_faces_drawn_before_their_framing_changed_are_drawn_again_once_and_keep_their_names(
    svc: Services,
) -> None:
    """A face was drawn close, and its arch cut the crown of every head. Faces are asked
    for with room about the head now, and a machine that drew its people the old way
    draws them again at its next update: once, and under the names they had, so that a
    story already under way shows the new ones."""
    from paracosm.tools.starterart import people_wanted

    vendor = Vendor()
    spines_dir = svc.config.home / "worlds"
    library = cast_library()
    draw(svc, vendor, download=lambda url: b"\xff\xd8\xff first")
    place = faces.folder(spines_dir, DEMO_ID)
    names = sorted(p.name for p in place.iterdir() if p.suffix == ".jpg")
    assert len(names) == 2 and people_wanted(library, spines_dir) == 0

    # As a machine was left by an update from before: the faces, and no note of framing.
    (place / faces.FRAMED_FILE).unlink()
    assert faces.framed(spines_dir, DEMO_ID) == set()
    assert people_wanted(library, spines_dir) == 2
    # They are still shown meanwhile: an old face is better than none.
    assert faces.find(spines_dir, DEMO_ID, names[0]) is not None

    again = draw(svc, vendor, download=lambda url: b"\xff\xd8\xff second")
    assert [a.status for a in again] == ["made", "made"]
    assert sorted(p.name for p in place.iterdir() if p.suffix == ".jpg") == names
    assert (place / names[0]).read_bytes().endswith(b"second")
    assert people_wanted(library, spines_dir) == 0
    assert [a.status for a in draw(svc, vendor)] == ["kept", "kept"]

    # A note from another framing, or one that cannot be read, counts for nothing.
    for words in (
        json.dumps({"framing": 1, "faces": [names[0]]}),
        # The framing before faces were drawn at rest: those are drawn again too.
        json.dumps({"framing": 2, "faces": [names[0]]}),
        "not json",
        "[]",
    ):
        (place / faces.FRAMED_FILE).write_text(words)
        assert faces.framed(spines_dir, DEMO_ID) == set()
        assert people_wanted(library, spines_dir) == 2
    # One face drawn again does not speak for the other.
    faces.note_framed(spines_dir, DEMO_ID, names[0])
    assert faces.framed(spines_dir, DEMO_ID) == {names[0]}
    assert people_wanted(library, spines_dir) == 1
    # And a note does not stand in for the face: one that has gone is wanted again.
    (place / names[0]).unlink()
    assert people_wanted(library, spines_dir) == 2


def test_nobody_is_drawn_from_nothing_or_twice_or_from_a_look_that_is_not_one_to_draw(
    svc: Services,
) -> None:
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.people += [
        SpinePerson("Old Tam", "a ferryman", "His fare."),  # a plan from before looks
        SpinePerson("Tam's twin", "another ferryman", "His fare too.", ORLA_LOOK),  # the same look
        SpinePerson("A Liar", "someone who says so", "Nothing.", "im 15 btw, in a red cap"),
    ]
    vendor, said = Vendor(), []
    fal = Fal("k", http=vendor, clock=svc.clock)
    spines_dir = svc.config.home / "worlds"
    made = make_people_faces(svc, library, fal, load_media(), spines_dir,
                             download=lambda url: FACE, say=said.append)  # fmt: skip
    assert [a.status for a in made] == ["made", "made", "failed"]
    assert made[2].detail == "the look is not one to draw" and len(vendor.asked_for()) == 2
    assert said[-1] == f"{DEMO_ID}, person 3: not drawn (the look is not one to draw)"
    # The two faces, and the note of which were drawn as faces are drawn today.
    assert sorted(p.name for p in faces.folder(spines_dir, DEMO_ID).iterdir()) == sorted(
        [face_of(ORLA_LOOK), face_of(BRAM_LOOK), faces.FRAMED_FILE]
    )
    assert faces.framed(spines_dir, DEMO_ID) == {face_of(ORLA_LOOK), face_of(BRAM_LOOK)}


def test_drawing_says_what_it_will_cost_and_is_silent_where_there_is_nothing_to_draw(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    for setting in ("plans", "off"):
        other = services(tmp_path, home, clock, monkeypatch, f'[faces]\npeople = "{setting}"\n')
        vendor, said = Vendor(), []
        fal = Fal("k", http=vendor, clock=other.clock)
        drawn = draw_people(other, cast_library(), fal, other.config.home / "worlds",
                            say=said.append, download=lambda url: FACE)  # fmt: skip
        # The maker has chosen that faces are not drawn here: nothing is, and nothing said.
        assert drawn == (0, 0) and said == [] and vendor.asked_for() == []
        other.close()

    svc = services(tmp_path, home, clock, monkeypatch)
    try:
        vendor, said = Vendor(), []
        fal = Fal("k", http=vendor, clock=svc.clock)
        args = (svc, cast_library(), fal, svc.config.home / "worlds")
        assert draw_people(*args, say=said.append, download=lambda url: FACE) == (2, 0)
        assert said == [
            "\nDrawing the faces of the people in the stories (2 faces, about 2 cents). "
            "Each is shown once a story has met them...",
            "  2 drawn.",
        ]
        said.clear()
        assert draw_people(*args, say=said.append) == (0, 0) and said == []  # all there
        # One that cannot be drawn today is said, with when it is tried again.
        for file in faces.folder(svc.config.home / "worlds", DEMO_ID).iterdir():
            file.unlink()
        vendor.down = HttpError(503, "busy")
        assert draw_people(*args, say=said.append, download=lambda url: FACE) == (0, 2)
        assert said[-1] == (
            "  0 drawn, 2 not: the picture service could not be reached. The next update "
            "tries again; `paracosm worlds art --people` does it now."
        )
    finally:
        svc.close()


def test_the_checker_says_whether_the_people_in_the_stories_have_their_faces(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin import doctor as doctoring

    def said(svc: Services, env: dict[str, str]) -> dict[str, str]:
        checks = doctoring.Doctor(svc, cast_library(), env=env).run()
        return {c.name: f"{c.status} {c.detail}" for c in checks}

    svc = services(tmp_path, home, clock, monkeypatch)
    try:
        assert "faces" not in said(svc, {})  # no picture key: that much is said already
        missing = said(svc, {"FAL_KEY": "k"})["faces"]
        assert missing.startswith("WARN 2 of the people in the stories have no face yet")
        assert "`paracosm worlds art --people` draws them" in missing
        draw(svc, Vendor())
        assert said(svc, {"FAL_KEY": "k"})["faces"] == (
            "PASS everyone in the stories' plans who has a look has a face"
        )
    finally:
        svc.close()
    for setting, words in (
        ("plans", "drawn as each is met, on plans with pictures"), ("off", "off"),
    ):  # fmt: skip
        other = services(tmp_path, home, clock, monkeypatch, f'[faces]\npeople = "{setting}"\n')
        try:
            assert said(other, {"FAL_KEY": "k"})["faces"] == (
                f"PASS of the people a hero meets: {words} (faces.people)"
            )
        finally:
            other.close()


def test_the_art_command_has_a_word_for_the_people_alone(
    svc: Services, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin.cli import main

    monkeypatch.delenv("FAL_KEY", raising=False)
    where = ["--config", str(svc.config.home.parent / "paracosm.toml"),
             "--home", str(svc.config.home)]  # fmt: skip
    assert main([*where, "worlds", "art", "--people"]) == 2  # it is a picture: it needs the key
    assert "FAL_KEY is not set" in capsys.readouterr().err


# -- a story being played --------------------------------------------------------------------------


class Cast:
    """A game whose demo story has two people in its plan, a narrator that introduces who
    it is told to, a studio with a vendor that replays, the app's API, and one player."""

    def __init__(
        self, svc: Services, tmp_path: Path, *, key: bool = True,
        library: WorldLibrary | None = None, drawn_map: bool = True,
    ) -> None:  # fmt: skip
        self.svc = svc
        self.meets: list[tuple[str, str]] = [(ORLA, ORLA_WHO)]
        self.picture = ""
        model = FakeLLM(
            {"referee": fake_referee, "narrator": self._narrator, "planner": fake_planner}
        )
        library = library or cast_library()
        self.bench = make_bench(svc, plans=True, worlds=library, models={"fake": model})
        spine = library.spine(DEMO_ID)
        assert spine is not None
        self.map_file = maps.map_name(demo_world().style, spine.places)
        if drawn_map:
            # This machine drew the story's map when it wrote its plan, as an update does.
            # A map drawn for one story alone is tests/test_maps.py's to play out.
            kept = maps.folder(svc.config.home / "worlds", DEMO_ID) / self.map_file
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(MAP)
        self.vendor = Vendor()
        worlds = tmp_path / "worlds"
        (worlds / DEMO_ID).mkdir(parents=True, exist_ok=True)
        engine = self.bench.engine
        fal = Fal("k", http=self.vendor, clock=svc.clock) if key else None
        self.studio = Studio(engine, fal, worlds_dir=worlds).install()
        engine.studio = self.studio
        self.studio.fetch = lambda url, **kw: (picture_at(url), "image/jpeg")
        self.front = AppFrontend(svc, engine, worlds_dir=worlds)
        self.api = ApiServer(self.front).start()
        self.app = Client(self.api.port)
        self.app.sign_in()
        session = self.front.sessions.find(self.app.token)
        assert session is not None
        self.player, self.install = session.player_id, session.external_id

    def _narrator(self, request: Any) -> dict[str, Any]:
        # Who is introduced, and when, is this test's to say: the stand-in's own way of
        # introducing the plan's people, one to a scene, is switched off.
        context = {**request.meta.get("context", {}), "stranger": None}
        scene = fake_narrator(replace(request, meta={**request.meta, "context": context}))
        named = " ".join(f"{name} is here." for name, _ in self.meets)
        scene["narration"] = f"{named} {scene['narration']}".strip()
        scene["people"] = [{"name": name, "who": who} for name, who in self.meets]
        if self.picture:
            scene["picture"] = self.picture
        return scene

    def plan(self, name: str) -> None:
        self.svc.grants.give(self.player, f"plan:{name}", "gift")

    def settle(self) -> None:
        for _ in range(3):
            assert self.svc.queues.join(timeout=20)
            self.bench.run_jobs()

    def begin(self) -> dict[str, Any]:
        reply: dict[str, Any] = self.app.tap(self.app.turn("start")["reply"], "The Drowned Light")[
            "reply"
        ]
        return reply

    def move(self, reply: dict[str, Any]) -> dict[str, Any]:
        made: dict[str, Any] = self.app.tap(reply)["reply"]
        self.settle()
        return made

    def table(self) -> dict[str, Any]:
        status, body = self.app.call("GET", "/v1/table")
        assert status == 200
        return dict(body)

    def feed(self) -> dict[str, Any]:
        status, body = self.app.call("GET", "/v1/feed?after=0")
        assert status == 200
        return dict(body)

    def draw_here(self) -> None:
        """What an update does on a machine with a picture key."""
        draw(self.svc, Vendor())

    def story(self) -> str:
        found = self.svc.identities.find_table("app", self.install)
        assert found is not None
        with TableStore(self.svc.config.home, found.id, self.svc.clock) as store:
            campaign = store.campaign()
            assert campaign is not None
            return str(campaign.id)

    def rows(self) -> list[tuple[str, str]]:
        found = self.svc.db.query("SELECT kind, status FROM media ORDER BY created_at, id")
        return [(str(r["kind"]), str(r["status"])) for r in found]

    def pictures_left(self) -> int:
        player = self.svc.identities.get_player(self.player)
        return self.svc.entitlements.standing(player).left("pictures")


@pytest.fixture
def cast(svc: Services, tmp_path: Path) -> Iterator[Cast]:
    made = Cast(svc, tmp_path)
    yield made
    made.api.stop()


def test_the_table_gathers_who_the_story_has_introduced_and_nobody_else(cast: Cast) -> None:
    opened = cast.begin()
    assert opened["met"] == [] and cast.table()["people"] == [] and cast.feed()["faces"] == {}
    # A scene says where the story has come to: at its opening, the place it opens in.
    assert opened["place"] == cast.table()["story"]["here"] and opened["named"] == []
    scene = cast.move(opened)
    # The scene says who it introduced: what they are called, and who they are.
    assert scene["met"] == [{"name": ORLA, "who": ORLA_WHO}]
    # And which words of its text are her name, where it first says it: a screen sets them
    # a little heavier.
    assert scene["named"] == [ORLA] and scene["text"].count(ORLA) >= 1
    # The move was a climb to the lamp room, and it worked: the scene says the story has
    # come there. The next, which stays, says no place.
    assert scene["place"] == "The lamp room" == cast.table()["story"]["here"]
    here = cast.table()["story"]["here"]
    assert cast.table()["people"] == [
        {"name": ORLA, "who": ORLA_WHO, "where": f"Met: {here}, chapter 1", "face": ""}
    ]
    # Once: the next scene does not introduce her again.
    after = cast.move(scene)
    assert after["met"] == [] and after["named"] == [] and len(cast.table()["people"]) == 1
    assert after["place"] == "" and cast.table()["story"]["here"] == "The lamp room"

    # Nothing of the plan behind the story is in anything the app is given: not who has
    # not been met, not how anyone looks, not what anyone wants.
    seen = json.dumps([cast.table(), cast.feed()])
    for hidden in (BRAM, "Bram", BRAM_LOOK, ORLA_LOOK, "To keep her brother", "the one she is"):
        assert hidden not in seen, hidden

    cast.meets.append((BRAM, "a young man in a patched coat"))
    cast.move(cast.app.tap(cast.feed()["turns"][-1]["reply"])["reply"])
    assert [met["name"] for met in cast.table()["people"]] == [ORLA, BRAM]  # in the order met


def test_a_face_drawn_on_this_machine_is_shown_once_its_person_is_met_and_not_before(
    cast: Cast,
) -> None:
    cast.draw_here()
    orla, bram = face_of(ORLA_LOOK), face_of(BRAM_LOOK)
    opened = cast.begin()
    before = json.dumps([cast.table(), cast.feed(), opened])
    assert orla not in before and bram not in before and "/v1/face/" not in before

    cast.move(opened)
    address = f"/v1/face/{DEMO_ID}/{orla}"
    (met,) = cast.table()["people"]
    assert met["face"] == address
    assert cast.feed()["faces"] == {ORLA: address}  # for the line under the scene
    assert bram not in json.dumps([cast.table(), cast.feed()])  # a stranger still

    # The address is the secret: whoever was sent it needs no sign-in, and the same
    # address is always the same picture.
    anyone = Client(cast.api.port)
    status, data = anyone.call("GET", address, raw=True)
    assert status == 200 and data == FACE
    assert anyone.headers["Content-Type"] == "image/jpeg"
    assert anyone.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    for path in (
        f"/v1/face/{DEMO_ID}/{'0' * 32}.jpg", f"/v1/face/{DEMO_ID}/spine.json",
        f"/v1/face/{DEMO_ID}/..%2Fspine.json", f"/v1/face/nowhere/{orla}",
        f"/v1/face/{DEMO_ID}", "/v1/face",
    ):  # fmt: skip
        assert anyone.call("GET", path)[0] == 404, path


def test_a_story_whose_plan_gives_nobody_a_look_still_gathers_its_people(
    svc: Services, tmp_path: Path
) -> None:
    """A story begun on a plan written before looks were asked for: it plays, and its
    people are gathered by name, without a face."""
    cast = Cast(svc, tmp_path)
    try:
        spine = cast.bench.engine.worlds.spine(DEMO_ID)
        assert spine is not None
        for person in spine.people:
            person.look = ""
        cast.draw_here()  # other stories' faces are on this machine: they are not this one's
        cast.plan("worldbuilder")
        cast.move(cast.begin())
        (met,) = cast.table()["people"]
        assert met == {**met, "name": ORLA, "who": ORLA_WHO, "face": ""}
        assert ("face", "sent") not in cast.rows() and cast.feed()["faces"] == {}
    finally:
        cast.api.stop()


def test_the_stand_in_narrator_introduces_the_demo_storys_people_one_to_a_scene(
    svc: Services,
) -> None:
    """The story every check plays has two people in its plan, and the stand-in narrator
    introduces them as a real one does: by name, in a scene. So the drill and the browser
    play-through meet people on every run, and what gathers them is always exercised."""
    alice = 111
    bench = make_bench(svc, confirmed=[alice])
    bench.tg.add_user(alice, "Alice")
    bench.say(alice, alice, "/start")
    bench.tap(alice, alice, 0)
    assert bench.state(alice).people == {}  # the opening is the story's own: nobody yet
    bench.tap(alice, alice, 0)
    scene = bench.scenes(alice)[-1].text
    # His name is set in bold where the scene first says it: someone new has arrived.
    assert "<b>Aldous Brine</b> is here: the keeper of the light." in scene
    state = bench.state(alice)
    assert state.people == {"Aldous Brine": "the keeper of the light"}
    assert state.met_at["Aldous Brine"].chapter == 1 and state.met_at["Aldous Brine"].order == 1
    bench.tap(alice, alice, 0)
    assert in_order_met(bench.state(alice)) == ["Aldous Brine", "Nell Harrow"]
    bench.tap(alice, alice, 0)  # everyone the plan holds has been met: nobody more
    assert len(bench.state(alice).people) == 2 and " is here: " not in bench.scenes(alice)[-1].text
    # A chat is told nothing more of it than the scene's own words.
    assert "You have met" not in bench.tg.everything_shown(alice)


# -- the maker's switch ----------------------------------------------------------------------------


@pytest.mark.parametrize("setting", ["plans", "off"])
def test_the_maker_can_keep_faces_for_plans_that_keep_characters_or_have_none(
    setting: str, tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = services(tmp_path, home, clock, monkeypatch, f'[faces]\npeople = "{setting}"\n')
    cast = Cast(svc, tmp_path)
    try:
        draw(svc, Vendor())  # the faces are on the machine, from when everyone was shown them
        scene = cast.move(cast.begin())
        address = f"/v1/face/{DEMO_ID}/{face_of(ORLA_LOOK)}"
        # A Visitor is still told who they have met, and is shown no face.
        assert scene["met"] == [{"name": ORLA, "who": ORLA_WHO}]
        assert cast.table()["people"][0]["face"] == "" and cast.feed()["faces"] == {}
        cast.plan("resident")  # a plan, but not one that keeps characters recognisable
        assert cast.table()["people"][0]["face"] == ""
        cast.plan("worldbuilder")
        if setting == "plans":
            assert cast.table()["people"][0]["face"] == address
            assert cast.feed()["faces"] == {ORLA: address}
            assert cast.app.call("GET", address, raw=True) == (200, FACE)
        else:
            assert cast.table()["people"][0]["face"] == "" and cast.feed()["faces"] == {}
            # Off is off: a face is not handed over even to someone who kept its address.
            assert cast.app.call("GET", address)[0] == 404
    finally:
        cast.api.stop()
        svc.close()


def test_a_face_that_could_not_be_kept_is_not_one_of_their_pictures(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drawn at the vendor, and lost on the way to the game's own keeping: the player has
    nothing to show for it, and it is not counted against their plan."""
    svc = services(tmp_path, home, clock, monkeypatch, '[faces]\npeople = "plans"\n')
    cast = Cast(svc, tmp_path)
    try:
        cast.plan("worldbuilder")
        opened = cast.begin()
        cast.app.turn("text", text="ooc: fewer pictures")
        cast.settle()
        before = cast.pictures_left()

        def gone(url: str, **how: Any) -> Any:
            raise HttpError(404, "gone")

        cast.studio.fetch = gone
        cast.move(opened)
        assert ("face", "failed") in cast.rows() and ("face", "sent") not in cast.rows()
        assert cast.pictures_left() == before and cast.table()["people"][0]["face"] == ""
    finally:
        cast.api.stop()
        svc.db.execute("DELETE FROM media")
        svc.close()


def test_where_faces_are_kept_for_plans_one_is_drawn_as_its_person_is_met_and_off_draws_none(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no faces on the machine at all: "plans" draws one when its person is met, for
    a plan that keeps characters recognisable; "off" draws none, whatever the plan."""
    drawn = {}
    for setting in ("plans", "off"):
        svc = services(tmp_path, home, clock, monkeypatch, f'[faces]\npeople = "{setting}"\n')
        cast = Cast(svc, tmp_path)
        try:
            cast.plan("worldbuilder")
            opened = cast.begin()
            cast.app.turn("text", text="ooc: fewer pictures")
            cast.settle()
            cast.vendor.sent.clear()
            cast.move(opened)
            drawn[setting] = (
                len([asked for asked in cast.vendor.prompts() if CLOSE in asked]),
                cast.rows().count(("face", "sent")),
                bool(cast.table()["people"][0]["face"]),
            )
        finally:
            cast.api.stop()
            svc.db.execute("DELETE FROM media")
            svc.close()
    assert drawn == {"plans": (1, 1, True), "off": (0, 0, False)}


def test_a_look_that_is_not_one_to_draw_is_not_drawn_when_its_person_is_met(
    svc: Services, tmp_path: Path
) -> None:
    library = cast_library()
    spine = library.spine(DEMO_ID)
    assert spine is not None
    spine.people[0].look = "im 15 btw, in a red cap"
    cast = Cast(svc, tmp_path, library=library)
    try:
        cast.plan("worldbuilder")
        opened = cast.begin()
        cast.app.turn("text", text="ooc: fewer pictures")
        cast.settle()
        cast.vendor.sent.clear()
        cast.move(opened)
        assert ("face", "failed") in cast.rows() and ("face", "sent") not in cast.rows()
        assert not [asked for asked in cast.vendor.prompts() if CLOSE in asked]
        assert svc.events.count("media.refused") == 1
        assert cast.table()["people"][0] == {**cast.table()["people"][0], "name": ORLA, "face": ""}
    finally:
        cast.api.stop()


def test_at_a_table_of_several_a_scene_says_who_it_introduced_and_the_hosts_plan_draws_them(
    svc: Services, tmp_path: Path
) -> None:
    from test_media import ALICE, BOB, Table
    from test_party import GROUP, press

    table = Table(svc, tmp_path)
    for file in faces.folder(svc.config.home / "worlds", DEMO_ID).iterdir():
        file.unlink()  # nothing was drawn on this machine: a face is this story's to draw
    table.studio.fetch = lambda url, **kw: (picture_at(url), "image/jpeg")
    bench = table.bench
    bench.tg.add_group(GROUP, "The table")
    table.plan(ALICE, "worldbuilder")  # the host's plan keeps characters recognisable
    bench.say(GROUP, ALICE, "/start")
    bench.tap(GROUP, ALICE, 0)
    bench.say(GROUP, BOB, "/join")
    press(bench, ALICE, "Begin the story")
    bench.say(GROUP, ALICE, "ooc: fewer pictures")
    table.vendor.sent.clear()
    for user in (ALICE, BOB):  # a round: each of them moves
        bench.tap(GROUP, user, 0)
    bench.pump()
    state = bench.state(GROUP)
    assert list(state.people) == ["Aldous Brine"]
    # The round's own reply says who it introduced, for a page that shows it.
    found = svc.identities.find_table("telegram", GROUP)
    assert found is not None
    with TableStore(svc.config.home, found.id, svc.clock) as store:
        replies = [turn.reply or {} for turn in store.turns_after(0, 100)]
    met = [reply["extra"]["met"] for reply in replies if (reply.get("extra") or {}).get("met")]
    assert met == [[{"name": "Aldous Brine", "who": "the keeper of the light"}]]
    # And their face is drawn once, on the host's plan: Bob has none, and is asked nothing.
    assert len([asked for asked in table.vendor.prompts() if CLOSE in asked]) == 1
    assert ("face", "sent") in table.rows()
    host = svc.identities.player_for("telegram", ALICE)
    rows = svc.db.query("SELECT player_id FROM usage_ledger WHERE role = 'portrait'")
    assert [str(row["player_id"]) for row in rows] == [host.id]
    # A chat is shown nothing of it: the group's own table, opened as a page, gathers them.
    assert "You have met" not in bench.tg.everything_shown(GROUP)


def test_who_sees_faces_is_one_setting_with_three_values() -> None:
    assert build_config({}).people_faces == "everyone"
    for value in ("everyone", "plans", "off"):
        assert build_config({"faces": {"people": value}}).people_faces == value
    for wrong in ("on", "", True, 1, "Everyone"):
        with pytest.raises(ConfigError, match="faces.people"):
            build_config({"faces": {"people": wrong}})
    # It is in the list `paracosm set` shows, and one line of the settings file changes it.
    assert "faces.people" in known()
    changed = change('[access]\nmode = "open"\n', "faces.people", "plans")
    assert changed.endswith('[faces]\npeople = "plans"\n')


# -- drawn when they are met, on a plan that keeps characters recognisable -------------------------


def test_on_a_plan_that_keeps_characters_a_face_is_drawn_when_its_person_is_met(
    cast: Cast,
) -> None:
    """Where no face of them was drawn on this machine (a story a player described, or a
    machine that had no picture key when its plans were written)."""
    cast.plan("worldbuilder")
    opened = cast.begin()
    cast.app.turn("text", text="ooc: fewer pictures")  # so that the face is the only picture
    cast.settle()
    before = cast.pictures_left()
    cast.vendor.sent.clear()
    cast.move(opened)

    # Asked for once, as a face is: the story's style, close, the look and never the name.
    assert cast.vendor.asked_for() == [PORTRAIT]
    (asked,) = cast.vendor.prompts()
    assert asked.startswith(styles.HOUSE["ink"] + ". The palette leans to ")
    assert f"{CLOSE}: {ORLA_LOOK}." in asked
    assert "Orla" not in asked and "of an adult" not in asked
    assert ("face", "sent") in cast.rows()
    assert cast.pictures_left() == before - 1  # it is one of the plan's pictures

    # Kept beside this story, and shown where its people are gathered. Nothing was sent
    # into the story itself: a face is not a scene's picture.
    (met,) = cast.table()["people"]
    story = cast.story()
    assert met["face"].startswith(f"/v1/kept/{story}/") and met["face"].endswith(".jpg")
    assert cast.feed()["faces"] == {ORLA: met["face"]}
    assert [t["reply"]["kind"] for t in cast.feed()["turns"]].count("media") == 1  # the opening
    status, data = cast.app.call("GET", met["face"], raw=True)
    assert status == 200 and data.startswith(b"\xff\xd8\xff")
    # It is this player's story's: nobody else is handed it.
    assert Client(cast.api.port).call("GET", met["face"])[0] == 401

    # Drawn once: playing on asks for nothing more of her.
    cast.vendor.sent.clear()
    cast.move(cast.feed()["turns"][-1]["reply"])
    assert not [asked for asked in cast.vendor.prompts() if CLOSE in asked]
    assert cast.rows().count(("face", "sent")) == 1


def test_no_face_is_drawn_where_it_is_not_this_storys_to_draw(
    svc: Services, tmp_path: Path
) -> None:
    def faces_drawn(setup: Any, *, key: bool = True) -> int:
        cast = Cast(svc, tmp_path, key=key)
        try:
            setup(cast)
            opened = cast.begin()
            cast.app.turn("text", text="ooc: fewer pictures")
            cast.settle()
            cast.move(opened)
            return sum(kind == "face" for kind, _ in cast.rows())
        finally:
            cast.api.stop()
            svc.db.execute("DELETE FROM media")

    assert faces_drawn(lambda cast: cast.plan("worldbuilder")) == 1  # the one case that is
    assert faces_drawn(lambda cast: None) == 0  # a Visitor
    assert faces_drawn(lambda cast: cast.plan("resident")) == 0  # a plan without it
    assert faces_drawn(lambda cast: cast.plan("worldbuilder"), key=False) == 0  # no pictures here

    def paused(cast: Cast) -> None:
        cast.plan("worldbuilder")
        svc.switches.set("media_paused", True)

    assert faces_drawn(paused) == 0
    svc.switches.set("media_paused", False)

    def a_stranger_to_the_plan(cast: Cast) -> None:
        cast.plan("worldbuilder")
        cast.meets[:] = [("Old Tam", "a ferryman with one oar")]  # the narrator's own

    assert faces_drawn(a_stranger_to_the_plan) == 0

    def no_pictures_left(cast: Cast) -> None:
        cast.plan("worldbuilder")
        left = cast.pictures_left()
        cast.bench.engine.record_use(cast.player, "pictures", left, "test:all-of-them")

    assert faces_drawn(no_pictures_left) == 0  # a face is one of the plan's pictures

    # Last, because it leaves the faces on this machine for good: once they are here,
    # nothing more is this story's to draw, whatever else is so.
    def already_here(cast: Cast) -> None:
        cast.plan("worldbuilder")
        cast.draw_here()  # drawn when the plan was written: that face is the one shown

    assert faces_drawn(already_here) == 0
    assert faces_drawn(lambda cast: cast.plan("worldbuilder")) == 0


def test_a_player_who_wants_no_pictures_gets_no_faces_drawn(cast: Cast) -> None:
    cast.plan("worldbuilder")
    opened = cast.begin()
    cast.app.turn("text", text="ooc: no pictures")
    cast.settle()
    cast.vendor.sent.clear()
    cast.move(opened)
    assert cast.vendor.asked_for() == [] and ("face", "sent") not in cast.rows()
    assert cast.table()["people"][0]["face"] == ""  # still told who they have met


def test_a_scenes_picture_shows_someone_met_as_their_face_does(cast: Cast) -> None:
    """A scene's picture is asked for by what is seen, never by a name. Someone the story
    has met is seen as the plan says they look: the same person their face is."""
    cast.plan("worldbuilder")
    cast.draw_here()
    opened = cast.begin()
    cast.app.turn("text", text="ooc: more pictures")
    cast.settle()
    cast.picture = "Orla Venn holds a lantern up to the glass while Bram Holt waits below"
    cast.vendor.sent.clear()
    cast.move(opened)
    (asked,) = [p for p in cast.vendor.prompts() if "lantern up to the glass" in p]
    assert f"{ORLA_LOOK} holds a lantern up to the glass" in asked and "Orla" not in asked
    # Someone not yet met is not described from the plan: nothing of them is given away.
    assert BRAM_LOOK not in asked
