"""Pictures the game keeps beside a story, and hands to nobody but that story's player."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from helpers import make_bench
from paracosm.api.front import AppFrontend
from paracosm.api.server import ApiServer
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.core.jobs import Job
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.ids import CAMPAIGN, TABLE, new_id
from paracosm.media import maps
from paracosm.media.fal import Fal
from paracosm.media.keepsake import Illustrator
from paracosm.media.studio import Studio
from paracosm.net import HttpUnreachable
from paracosm.store import mediastore
from paracosm.store.tables import TableStore
from test_api import TOKEN, Client
from test_media import ALICE, Table, Vendor

DAY = 86_400.0
JPEG, PNG, WEBP = b"\xff\xd8\xff\xe0", b"\x89PNG\r\n\x1a\n", b"RIFF\x00\x00\x00\x00WEBP"


def picture_at(url: str) -> bytes:
    """What the vendor would hand over at an address: a picture, and a different one at
    each address."""
    return JPEG + b" a picture made at " + url.encode()


class Gallery:
    """A game with a studio and the app's API, a vendor that replays what it really
    answered, and one player in the app."""

    def __init__(self, svc: Services, tmp_path: Path) -> None:
        self.svc = svc
        self.bench = make_bench(svc, plans=True)
        self.vendor = Vendor()
        worlds = tmp_path / "worlds"
        (worlds / DEMO_ID).mkdir(parents=True)
        # The story's map, as an update leaves it on a machine with a picture key: what is
        # counted here is the pictures a story keeps. (tests/test_maps.py has the map
        # that is drawn for one story and kept beside it.)
        charted = maps.folder(svc.config.home / "worlds", DEMO_ID)
        charted.mkdir(parents=True, exist_ok=True)
        (charted / maps.map_name(demo_world().style, demo_spine().places)).write_bytes(JPEG)
        engine = self.bench.engine
        self.studio = Studio(engine, Fal("k", http=self.vendor, clock=svc.clock),
                             worlds_dir=worlds).install()  # fmt: skip
        engine.studio = self.studio
        Illustrator(self.studio).install()
        self.fetched: list[str] = []
        self.unreachable = False
        self.studio.fetch = self._fetch
        self.front = AppFrontend(svc, engine, worlds_dir=worlds)
        self.api = ApiServer(self.front).start()
        self.app = self.client()
        self.app.sign_in()
        session = self.front.sessions.find(self.app.token)
        assert session is not None
        self.player, self.install = session.player_id, session.external_id

    def _fetch(self, url: str, *, max_bytes: int, timeout: float = 20.0) -> tuple[bytes, str]:
        self.fetched.append(url)
        if self.unreachable:
            raise HttpUnreachable("fal.media")
        return picture_at(url), "image/jpeg"

    def client(self) -> Client:
        return Client(self.api.port)

    def plan(self, name: str) -> None:
        self.svc.grants.give(self.player, f"plan:{name}", "gift")

    def settle(self) -> None:
        for _ in range(3):
            assert self.svc.queues.join(timeout=20)
            self.bench.run_jobs()

    def play_to_the_end(self) -> None:
        reply = self.app.tap(self.app.turn("start")["reply"], "The Drowned Light")["reply"]
        self.app.turn("text", text="ooc: fewer pictures")
        for _ in range(40):
            if reply["kind"] == "ending":
                break
            reply = self.app.tap(reply)["reply"]
        assert reply["kind"] == "ending"
        self.settle()

    def pictures(self, app: Client | None = None) -> list[dict[str, Any]]:
        return [turn["reply"] for turn in (app or self.app).feed(after=0)
                if turn["reply"]["kind"] == "media"]  # fmt: skip

    def table(self) -> str:
        found = self.svc.identities.find_table("app", self.install)
        assert found is not None
        return found.id

    def folder(self) -> Path:
        return self.svc.config.home / "tables" / self.table() / "kept"

    def kept_files(self) -> list[Path]:
        return sorted(p for p in self.folder().rglob("*") if p.is_file())


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\npages = ""\n'
        "new_installs_per_address = 0\n"
    )
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("app_devices", True)
    yield services
    services.close()


@pytest.fixture
def gallery(svc: Services, tmp_path: Path) -> Iterator[Gallery]:
    made = Gallery(svc, tmp_path)
    yield made
    made.api.stop()


# -- what is kept, and who is handed it ------------------------------------------------------------


def test_the_picture_a_story_ends_on_is_kept_and_handed_to_its_player_alone(
    gallery: Gallery,
) -> None:
    gallery.plan("resident")
    gallery.play_to_the_end()
    (ending,) = [p for p in gallery.pictures() if p["url"].startswith("/v1/kept/")]
    (file,) = gallery.kept_files()
    assert ending["url"] == f"/v1/kept/{file.parent.name}/{file.name}"
    assert len(gallery.fetched) == 1 and gallery.fetched[0].startswith("https://v3b.fal.media/")

    status, data = gallery.app.call("GET", ending["url"], raw=True)
    assert status == 200 and data == picture_at(gallery.fetched[0]) == file.read_bytes()
    assert gallery.app.headers["Content-Type"] == "image/jpeg"
    # Theirs alone: no cache between the game and their app may hold it.
    assert gallery.app.headers["Cache-Control"] == "private, max-age=31536000, immutable"
    assert gallery.app.headers["X-Content-Type-Options"] == "nosniff"

    # Not without a sign-in, and not to another player, who is told there is no such thing.
    stranger = gallery.client()
    assert stranger.call("GET", ending["url"])[0] == 401
    stranger.sign_in()
    stranger.turn("start")
    assert stranger.call("GET", ending["url"]) == (
        404, {"error": "not_found", "message": "there is no such picture"},
    )  # fmt: skip
    # Nor is anything else in the table's folder handed over, whatever is asked for.
    story = file.parent.name
    for path in (f"/v1/kept/{story}/table.db", f"/v1/kept/{story}/..%2Ftable.db",
                 f"/v1/kept/{story}/{'0' * 32}.jpg", "/v1/kept/..%2F..%2Fmain.db/x.jpg",
                 f"/v1/kept/{story}", "/v1/kept"):  # fmt: skip
        assert gallery.app.call("GET", path)[0] == 404, path


def test_what_was_of_the_moment_fades_with_the_vendor_and_what_was_kept_stays(
    gallery: Gallery, clock: FakeClock
) -> None:
    gallery.plan("resident")
    reply = gallery.app.tap(gallery.app.turn("start")["reply"], "The Drowned Light")["reply"]
    gallery.app.turn("text", text="ooc: more pictures")
    for _ in range(40):
        gallery.settle()  # a scene's picture is made while that scene is still on screen
        if reply["kind"] == "ending":
            break
        reply = gallery.app.tap(reply)["reply"]
    shown = gallery.pictures()
    passing = [p for p in shown if p["url"].startswith("https://")]
    kept = [p for p in shown if p["url"].startswith("/v1/kept/")]
    # Scenes along the way, and the two the game keeps: the one the story opened on and
    # the one it ended on. (This vendor answers every request with the same picture, so
    # the two are kept under one name; each is still its own scene's.)
    assert passing and len(kept) == 2 and kept[0]["of"] != kept[1]["of"]
    # A day on, the vendor has deleted its own. The feed lists what can still be shown.
    clock.advance(DAY)
    gallery.app.sign_in()
    assert [p["url"] for p in gallery.pictures()] == [kept[0]["url"], kept[1]["url"]]
    assert gallery.app.call("GET", kept[0]["url"], raw=True)[0] == 200


def test_a_picture_that_cannot_be_copied_is_shown_from_the_vendor_for_its_day(
    gallery: Gallery, clock: FakeClock
) -> None:
    gallery.plan("resident")
    gallery.unreachable = True
    gallery.play_to_the_end()
    (ending,) = gallery.pictures()
    assert ending["url"].startswith("https://v3b.fal.media/") and gallery.kept_files() == []
    clock.advance(DAY)
    gallery.app.sign_in()
    assert gallery.pictures() == []


def test_nothing_is_fetched_from_anywhere_but_the_vendors_own_file_hosts(
    gallery: Gallery,
) -> None:
    gallery.plan("resident")
    gallery.play_to_the_end()
    story = gallery.kept_files()[0].parent.name
    gallery.fetched.clear()
    job = Job(id="jb_x", kind="picture", table_id=gallery.table(), payload={"campaign": story},
              priority=5, attempts=1)  # fmt: skip
    elsewhere = (
        "http://v3b.fal.media/files/a.jpg", "https://example.com/fal.media/a.jpg",
        "https://fal.media.example.com/a.jpg", "https://notfal.media/a.jpg",
        "https://127.0.0.1/a.jpg", "file:///etc/passwd", "https://[::1]/a.jpg", "",
    )  # fmt: skip
    for url in elsewhere:
        assert gallery.studio.kept(job, url) == url, url
    assert gallery.fetched == []
    assert gallery.studio.kept(job, "https://fal.media/files/b.jpg").startswith("/v1/kept/")
    assert gallery.fetched == ["https://fal.media/files/b.jpg"]


def test_telegram_keeps_its_own_pictures_so_nothing_is_copied_for_it(
    svc: Services, tmp_path: Path
) -> None:
    table = Table(svc, tmp_path)
    fetched: list[str] = []
    table.studio.fetch = lambda url, **kw: (fetched.append(url), (picture_at(url), "image/jpeg"))[1]
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: fewer pictures")
    for _ in range(12):
        if table.bench.state(ALICE).ended:
            break
        table.bench.tap(ALICE, ALICE, 0)
    table.bench.run_jobs()
    assert [m.split(":", 1)[0] for m in table.media(ALICE)][-1] == "photo"
    assert fetched == []


# -- a chronicle -----------------------------------------------------------------------------------


def test_a_chronicles_three_pictures_are_kept_and_still_there_a_day_later(
    gallery: Gallery, clock: FakeClock
) -> None:
    gallery.plan("worldbuilder")
    gallery.play_to_the_end()
    before = len(gallery.kept_files())
    shelf = gallery.app.turn("command", name="saves")["reply"]
    story = gallery.app.tap(shelf, "1. ")["reply"]
    said = gallery.app.tap(story, "illustrated")["reply"]
    assert said["text"].startswith("The chronicler is at work on The Drowned Light")
    gallery.settle()
    chapters = [p for p in gallery.pictures() if " of 3 · " in p["text"]]
    assert len(chapters) == 3 and all(p["url"].startswith("/v1/kept/") for p in chapters)
    # The vendor's fixture hands back one address, so the three are one picture here: what
    # matters is that each is shown from the game's own copy.
    assert len(gallery.kept_files()) >= before
    clock.advance(3 * DAY)
    gallery.app.sign_in()
    later = [p for p in gallery.pictures() if " of 3 · " in p["text"]]
    assert [p["text"] for p in later] == [p["text"] for p in chapters]
    assert all(gallery.app.call("GET", p["url"], raw=True)[0] == 200 for p in later)


def test_a_chronicle_whose_pictures_were_lost_still_reads(gallery: Gallery) -> None:
    """As after a restore from a backup, which holds every story's words and no pictures."""
    gallery.plan("worldbuilder")
    gallery.play_to_the_end()
    shelf = gallery.app.turn("command", name="saves")["reply"]
    gallery.app.tap(gallery.app.tap(shelf, "1. ")["reply"], "illustrated")
    gallery.settle()
    words = [p["text"] for p in gallery.pictures() if " of 3 · " in p["text"]]
    assert len(words) == 3
    for file in gallery.kept_files():
        file.unlink()
    assert not any(p["url"].startswith("/v1/kept/") for p in gallery.pictures())
    told = [
        turn["reply"] for turn in gallery.app.feed(after=0) if " of 3 · " in turn["reply"]["text"]
    ]
    assert [said["text"] for said in told] == words
    assert all((said["kind"], said["url"], said["media"]) == ("notice", "", "") for said in told)


# -- deleting --------------------------------------------------------------------------------------


def test_deleting_a_story_deletes_its_pictures_and_what_was_written_under_them(
    gallery: Gallery,
) -> None:
    gallery.plan("worldbuilder")
    gallery.play_to_the_end()
    shelf = gallery.app.turn("command", name="saves")["reply"]
    gallery.app.tap(gallery.app.tap(shelf, "1. ")["reply"], "illustrated")
    gallery.settle()
    urls = [p["url"] for p in gallery.pictures() if p["url"].startswith("/v1/kept/")]
    assert len(urls) >= 2 and gallery.kept_files()

    shelf = gallery.app.turn("command", name="saves")["reply"]
    asked = gallery.app.tap(gallery.app.tap(shelf, "1. ")["reply"], "Delete")["reply"]
    gallery.app.tap(asked, "delete it")
    gallery.settle()
    assert gallery.kept_files() == []
    assert all(gallery.app.call("GET", url)[0] == 404 for url in urls)
    assert gallery.pictures() == []
    # The chapters' words were the story retold. No turn of this table still holds them.
    with TableStore(gallery.svc.config.home, gallery.table(), gallery.svc.clock) as store:
        left = [turn for turn in store.turns_after(0, 500) if turn.reply]
    assert not any("How It Began" in str(turn.reply) or "of 3" in str(turn.reply) for turn in left)


def test_deleting_the_account_deletes_them_with_everything_else(gallery: Gallery) -> None:
    gallery.plan("resident")
    gallery.play_to_the_end()
    folder = gallery.folder()
    assert gallery.kept_files()
    asked = gallery.app.turn("command", name="deletemydata")["reply"]
    gallery.app.tap(asked, "Delete everything")
    gallery.settle()
    assert not folder.exists() and not folder.parent.exists()


# -- the store itself ------------------------------------------------------------------------------


def test_only_a_picture_is_kept_and_only_so_many(svc: Services) -> None:
    home = svc.config.home
    table = svc.identities.table_for("app", "dev_" + "a" * 32, "private")
    with TableStore(home, table.id, svc.clock):
        pass  # the table's folder exists once it has been played at
    story = new_id(CAMPAIGN)
    assert mediastore.keep(home, table.id, story, JPEG + b"one", "image/jpeg")
    assert mediastore.keep(home, table.id, story, PNG + b"two", "image/png; charset=binary")
    assert mediastore.keep(home, table.id, story, WEBP + b"three", "image/webp")
    for data, kind in ((b"<html>", "text/html"), (b"<svg/>", "image/svg+xml"),
                       (b"not a jpeg", "image/jpeg"), (JPEG, "image/png"), (b"", "image/jpeg"),
                       # A picture in truth, said to be something else, is not kept as it.
                       (WEBP + b"four", "text/html"), (JPEG + b"four", "application/pdf"),
                       (JPEG + b"x" * mediastore.MAX_BYTES, "image/jpeg")):  # fmt: skip
        assert mediastore.keep(home, table.id, story, data, kind) is None
    # A story that is not one, and a table that has never been played at, keep nothing.
    assert mediastore.keep(home, table.id, "../../etc", JPEG + b"x", "image/jpeg") is None
    assert mediastore.keep(home, new_id(TABLE), story, JPEG + b"x", "image/jpeg") is None
    # The same picture twice is one picture.
    name = mediastore.keep(home, table.id, story, JPEG + b"one", "image/jpeg")
    assert name is not None and mediastore.read(home, table.id, story, name) == (
        JPEG + b"one", "image/jpeg",
    )  # fmt: skip
    folder = home / "tables" / table.id / "kept" / story
    assert len(list(folder.iterdir())) == 3
    for number in range(mediastore.MOST_PER_STORY):
        mediastore.keep(home, table.id, story, JPEG + str(number).encode(), "image/jpeg")
    assert len(list(folder.iterdir())) == mediastore.MOST_PER_STORY
    # A story that has kept all it may keeps no more, and still has what it kept.
    assert mediastore.keep(home, table.id, story, JPEG + b"one more", "image/jpeg") is None
    assert mediastore.keep(home, table.id, story, JPEG + b"one", "image/jpeg") == name
    # Only a name the store itself would have made is ever looked for: not the table's own
    # file two folders up, which is there to be found.
    assert (folder / "../../table.db").is_file()
    for bad in ("../../table.db", "../table.db", "table.db", "a.jpg", name.replace(".jpg", ".exe"),
                name + "/..", name.upper()):  # fmt: skip
        assert mediastore.find(home, table.id, story, bad) is None, bad
    # And a link by a kept picture's name is not followed to what it points at.
    linked = "0" * 32 + ".jpg"
    (folder / linked).symlink_to(folder / "../../table.db")
    assert mediastore.find(home, table.id, story, linked) is None
    (folder / linked).unlink()
    assert mediastore.drop_story(home, table.id, story) == mediastore.MOST_PER_STORY
    assert not folder.exists() and mediastore.read(home, table.id, story, name) is None


# -- the hero's portrait ---------------------------------------------------------------------------


def scenes_drawn(table: Table) -> list[dict[str, Any]]:
    return [s["body"] for s in table.vendor.sent
            if s["method"] == "POST" and "edit-image" in s["url"]]  # fmt: skip


def test_a_heros_portrait_is_kept_and_reused_once_the_vendor_has_let_it_go(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    """The hero is drawn from one portrait for the whole story. A face drawn again every
    day would not stay the same face."""
    table = Table(svc, tmp_path)
    table.studio.fetch = lambda url, **kw: (picture_at(url), "image/jpeg")
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.tap(ALICE, ALICE, 0)
    first = scenes_drawn(table)
    assert len(first) == 1 and first[0]["image_urls"][0].startswith("https://v3b.fal.media/")
    portraits = [url for url in table.vendor.asked_for() if url.endswith("klein/text-to-image")]
    assert len(portraits) == 1

    clock.advance(21 * 3600)  # the vendor's own copy is gone, or about to be
    table.bench.tap(ALICE, ALICE, 0)
    again = scenes_drawn(table)[-1]
    reference = again["image_urls"][0]
    assert reference.startswith("data:image/jpeg;base64,")
    assert base64.b64decode(reference.split(",", 1)[1]) == picture_at(first[0]["image_urls"][0])
    # No second portrait was drawn, or paid for.
    portraits = [url for url in table.vendor.asked_for() if url.endswith("klein/text-to-image")]
    assert len(portraits) == 1


def test_a_portrait_that_could_not_be_kept_is_drawn_again_as_before(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    table = Table(svc, tmp_path)

    def gone(url: str, **kw: Any) -> tuple[bytes, str]:
        raise HttpUnreachable("fal.media")

    table.studio.fetch = gone
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.tap(ALICE, ALICE, 0)
    clock.advance(21 * 3600)
    table.bench.tap(ALICE, ALICE, 0)
    portraits = [url for url in table.vendor.asked_for() if url.endswith("klein/text-to-image")]
    assert len(portraits) == 2
    assert scenes_drawn(table)[-1]["image_urls"][0].startswith("https://")
