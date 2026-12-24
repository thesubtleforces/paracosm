"""The face of a hero a player made of a sentence.

The maker's answer to Review 8 (23 December): drawn once when the hero is made, for the
plans that keep characters recognisable, and used in every story after. Free players keep
the plain arch.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.admin import retention
from paracosm.app import Services
from paracosm.core.heroes import COMING, FACE_WAIT_SECONDS, OWN
from paracosm.core.jobs import Job
from paracosm.core.stories import TASTE_PICTURES
from paracosm.game.demo import DEMO_ID
from paracosm.media import styles
from paracosm.media.studio import OWN_FACE_JOB, PICTURE_JOB, PRIORITY
from paracosm.net import HttpError
from paracosm.store import mediastore
from paracosm.store.db import MIGRATIONS, MainDB
from paracosm.store.sqlite_util import Database
from test_api import Client
from test_faces import PORTRAIT, Cast, svc  # noqa: F401  (its fixture: the app's door is open)
from test_kept import picture_at

ALICE = 111
KEEPER = "a retired lighthouse keeper with a bad knee and a long memory"
FERRYMAN = "a ferryman with one good eye and a debt"
ADULT = "A bust portrait of an adult, "  # how a hero's portrait is asked for


@pytest.fixture
def cast(svc: Services, tmp_path: Path) -> Iterator[Cast]:  # noqa: F811
    made = Cast(svc, tmp_path)
    yield made
    made.api.stop()


def tell(cast: Cast, sentence: str) -> Any:
    body = {"id": secrets.token_hex(8), "sentence": sentence, "agree": True}
    status, made = cast.app.call("POST", "/v1/hero", body)
    assert status == 200
    return made


def mine(cast: Cast) -> dict[str, Any]:
    """Their own hero, as the shelf has them."""
    _, home = cast.app.call("GET", "/v1/home")
    (world,) = [w for w in home["worlds"] if w["id"] == DEMO_ID]
    own: dict[str, Any] = world["heroes"][-1]
    assert own.get("own") is True
    return own


def kept(cast: Cast) -> list[str]:
    folder = cast.svc.config.home / mediastore.FACES_DIR
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def on_its_way(cast: Cast, since: float = 0.0) -> None:
    """Write their face down as asked for and not yet drawn, as it is while a job runs."""
    asked = cast.svc.clock.now() - since
    cast.svc.db.execute("UPDATE heroes SET face = ?", (f"{COMING}:{asked!r}",))


def the_job(cast: Cast, attempts: int = 1) -> Job:
    """The job that draws their face, as the game would run it."""
    row = cast.svc.db.query_one(
        "SELECT id, table_id, payload FROM jobs WHERE kind = 'own_face' ORDER BY created_at DESC"
    )
    assert row is not None
    return Job(id=row["id"], kind="own_face", table_id=row["table_id"],
               payload=json.loads(row["payload"]), priority=2, attempts=attempts)  # fmt: skip


def in_a_chat(cast: Cast, plan: str = "worldbuilder") -> str:
    """Someone in a chat that can be sent pictures, on a plan. Returns their account's id."""
    bench = cast.bench
    bench.tg.add_user(ALICE, "Alice")
    send = bench.frontend.deliverer.media
    cast.studio.shows["telegram"] = lambda chat, kind, source, caption, story="", of=0: send(
        chat, kind, source, caption
    )
    alice = cast.svc.identities.player_for("telegram", ALICE)
    cast.svc.identities.confirm_age(alice.id, cast.svc.config.terms_version)
    if plan:
        cast.svc.grants.give(alice.id, f"plan:{plan}", "gift")
    return str(alice.id)


def test_on_a_plan_that_keeps_characters_their_face_is_drawn_once_when_they_are_made(
    cast: Cast,
) -> None:
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    hero = tell(cast, KEEPER)["hero"]
    # It is being drawn behind the answer: the shelf says so, and a screen may look again.
    assert (mine(cast)["face"], mine(cast)["coming"]) == ("", True)
    cast.settle()

    # Asked for once, as a hero's portrait is: the plainest of the house styles (no story
    # is theirs), the look, and never the name.
    assert cast.vendor.asked_for() == [PORTRAIT]
    (asked,) = cast.vendor.prompts()
    assert asked.startswith(styles.HOUSE["gouache"] + ". A bust portrait")
    assert ADULT in asked and hero["look"] in asked and "Natural skin tones." in asked
    assert hero["name"] not in asked and hero["name"].split()[0] not in asked
    assert ("own_face", "sent") in cast.rows()
    assert cast.pictures_left() == before - 1  # it is one of the plan's pictures
    paid = cast.svc.db.query_one(
        "SELECT cost_usd, player_id FROM usage_ledger WHERE role = 'portrait'"
    )
    assert paid is not None and (paid["cost_usd"], paid["player_id"]) == (0.008, cast.player)

    # Kept for them, and given with the hero wherever the hero is listed.
    own = mine(cast)
    assert own["coming"] is False
    assert own["face"].startswith("/v1/kept/hero/") and own["face"].endswith(".jpg")
    assert kept(cast) == [own["face"].rsplit("/", 1)[1]]
    status, data = cast.app.call("GET", own["face"], raw=True)
    assert status == 200 and data.startswith(picture_at("")[:3])
    # Nothing was sent into a story's page: a face is not a scene's picture.
    assert cast.feed()["turns"] == []
    # Theirs alone: nobody signed out is handed it, and nobody else by its name.
    assert Client(cast.api.port).call("GET", own["face"])[0] == 401
    other = Client(cast.api.port)
    other.sign_in()
    assert other.call("GET", own["face"])[0] == 404
    assert other.call("GET", "/v1/kept/hero/" + "0" * 32 + ".jpg")[0] == 404
    # Drawn once: looking again asks for nothing more.
    cast.vendor.sent.clear()
    mine(cast)
    cast.settle()
    assert cast.vendor.sent == []


@pytest.mark.parametrize(
    "why",
    [
        "a free player",
        "a plan that keeps no faces",
        "no pictures left",
        "pictures paused",
        "no key",
    ],
)
def test_anyone_elses_hero_stands_in_the_plain_arch(
    svc: Services,  # noqa: F811
    tmp_path: Path,
    why: str,
) -> None:
    cast = Cast(svc, tmp_path, key=why != "no key")
    try:
        if why == "a plan that keeps no faces":
            cast.plan("resident")  # it has pictures, and does not keep characters the same
            assert cast.pictures_left() > 0
        elif why != "a free player":
            cast.plan("worldbuilder")
        if why == "no pictures left":
            left = cast.pictures_left()
            cast.bench.engine.record_use(cast.player, "pictures", left, "spent")
        if why == "pictures paused":
            svc.switches.set("media_paused", True)
        assert tell(cast, KEEPER)["hero"]
        cast.settle()
        assert (mine(cast)["face"], mine(cast)["coming"]) == ("", False)
        assert cast.vendor.sent == [] and cast.rows() == [] and kept(cast) == []
    finally:
        cast.api.stop()


def test_another_in_their_place_or_forgotten_and_the_face_goes_with_them(cast: Cast) -> None:
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    first = mine(cast)["face"]
    # Someone else in their place: the old face is nobody's, and the new hero has their own.
    tell(cast, FERRYMAN)
    assert cast.app.call("GET", first)[0] == 404 and kept(cast) == []
    cast.settle()
    second = mine(cast)["face"]
    assert second and second != first and kept(cast) == [second.rsplit("/", 1)[1]]
    # Another again, with nobody to draw them: the hero before them leaves no face behind,
    # not even its name.
    cast.svc.switches.set("media_paused", True)
    tell(cast, "a pearl diver who can hold her breath for four minutes")
    assert kept(cast) == [] and cast.bench.engine.heroes.face(cast.player) == ""
    cast.svc.switches.set("media_paused", False)
    tell(cast, KEEPER)
    cast.settle()
    third = mine(cast)["face"]
    assert third and kept(cast) == [third.rsplit("/", 1)[1]]
    # Forgotten: nothing of them is kept.
    cast.app.turn("command", name="hero", text="forget")
    assert kept(cast) == [] and cast.app.call("GET", third)[0] == 404
    assert cast.bench.engine.heroes.face(cast.player) == ""


@pytest.mark.parametrize(
    "why", ["let go", "no pictures left by then", "no portrait in the price list"]
)
def test_with_nobody_to_draw_for_or_nothing_to_draw_with_nothing_is_drawn(
    cast: Cast, why: str
) -> None:
    """A job that finds its hero let go before it began, or the last of the player's
    pictures spent meanwhile, asks no picture model for anything."""
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    tell(cast, KEEPER)
    if why == "let go":
        cast.app.turn("command", name="hero", text="forget")
    if why == "no pictures left by then":
        cast.bench.engine.record_use(cast.player, "pictures", before, "spent meanwhile")
        before = 0
    if why == "no portrait in the price list":
        images = {k: v for k, v in cast.studio.config.images.items() if k != "portrait"}
        cast.studio.config = replace(cast.studio.config, images=images)
    cast.settle()
    assert cast.rows() == [("own_face", "skipped")]
    assert cast.vendor.sent == [] and cast.pictures_left() == before and kept(cast) == []
    # And nothing is waited for.
    assert cast.bench.engine.heroes.face_state(cast.player) == ("", False)


@pytest.mark.parametrize("how", ["replaced", "let go"])
def test_a_hero_replaced_or_let_go_while_their_face_is_drawn_is_given_none(
    cast: Cast, how: str
) -> None:
    """The few seconds a face takes are long enough to change one's mind in. The face that
    arrives is for the hero made at one moment: with them gone, it is nobody's."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    fetch = cast.studio.fetch
    second: dict[str, Any] = {}

    def meanwhile(url: str, **how_to: Any) -> Any:
        cast.studio.fetch = fetch  # once: while the first face is on its way
        cast.svc.clock.advance(1.0)
        if how == "replaced":
            second.update(tell(cast, FERRYMAN)["hero"])
        else:
            cast.app.turn("command", name="hero", text="forget")
        return fetch(url, **how_to)

    cast.studio.fetch = meanwhile
    before = cast.pictures_left()
    cast.settle()
    assert cast.rows().count(("own_face", "skipped")) == 1
    # Thrown away: not one of their pictures spent, and nothing of it left in the record.
    assert cast.pictures_left() == before - (how == "replaced")
    assert not [row for row in cast.svc.db.query("SELECT url FROM media") if row["url"]]
    if how == "let go":
        assert kept(cast) == [] and cast.bench.engine.heroes.face(cast.player) == ""
        return
    # The one they have now has their own face, and the first hero's is not left lying.
    assert cast.rows().count(("own_face", "sent")) == 1
    (name,) = kept(cast)
    assert mine(cast)["name"] == second["name"] and mine(cast)["face"].endswith(name)


def test_a_job_run_again_draws_nothing_again(cast: Cast) -> None:
    """A game that stops in the middle of a job runs it again when it is back. A face
    already drawn is not paid for twice, and one already kept is not asked for at all."""
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    tell(cast, KEEPER)
    job = the_job(cast)
    at_the_vendor: list[str] = []
    cast.studio.fetch = lambda url, **how: at_the_vendor.append(url) or (
        picture_at(url), "image/jpeg",
    )  # fmt: skip
    cast.settle()
    (name,) = kept(cast)
    asked = len(cast.vendor.sent)
    cast.studio.own_face_job(job)  # done already: nothing happens
    assert len(cast.vendor.sent) == asked and kept(cast) == [name]
    # Kept: where the vendor had it is not left in the game's own record of what it made.
    assert cast.svc.db.scalar("SELECT url FROM media WHERE id = ?", (job.id,)) == ""
    # Stopped after the picture was made and before it was kept: it is kept from where it
    # was made, the vendor is not asked for another, and it is counted once.
    made = "UPDATE media SET status = 'made', url = ? WHERE id = ?"
    cast.svc.db.execute(made, (at_the_vendor[0], job.id))
    on_its_way(cast)
    mediastore.drop_face(cast.svc.config.home, name)
    cast.studio.own_face_job(job)
    assert len(cast.vendor.sent) == asked and kept(cast) == [name]
    assert mine(cast)["face"].endswith(name) and cast.pictures_left() == before - 1
    # Stopped after their face was written down and before the job was: by the time it
    # runs again the vendor has let the picture go. The face they were given stands.
    fetched: list[str] = []
    cast.studio.fetch = lambda url, **how: fetched.append(url) or (picture_at(url), "image/jpeg")
    cast.svc.db.execute(made, (at_the_vendor[0], job.id))
    cast.svc.db.execute("DELETE FROM allowance_use")  # the stop came before it was counted
    cast.bench.engine.record_use(cast.player, "pictures", before, "all spent since")
    cast.studio.own_face_job(job)
    assert fetched == [] and mine(cast)["face"].endswith(name) and kept(cast) == [name]
    assert cast.rows() == [("own_face", "sent")]
    used = cast.svc.db.scalar("SELECT COALESCE(SUM(n), 0) FROM allowance_use")
    assert used == before + 1  # theirs, and counted, though nothing was left to draw another
    # A face they were given is not taken away by anything that gives up on drawing one.
    cast.bench.engine.heroes.unfaced(cast.player, job.payload["made_at"])
    assert mine(cast)["face"].endswith(name)
    cast.svc.db.execute("DELETE FROM allowance_use")
    # And nothing is ever fetched from anywhere but the vendor's own hosts.
    cast.svc.db.execute(made, ("https://elsewhere.example/a.jpg", job.id))
    on_its_way(cast)
    cast.studio.own_face_job(job)
    assert fetched == [] and (mine(cast)["face"], mine(cast)["coming"]) == ("", False)


@pytest.mark.parametrize("fails", ["the vendor", "the look", "the copy"])
def test_a_stop_while_giving_up_leaves_nothing_waited_for(cast: Cast, fails: str) -> None:
    """Giving up is two things written down, and the game may stop between them. What is
    written first is that nothing is waited for: a face that is never coming is not said
    to be on its way for ever."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    job = the_job(cast)
    fetch = cast.studio.fetch
    if fails == "the vendor":
        cast.vendor.down = HttpError(500, "the vendor is away")
    if fails == "the look":
        look = "a figure in nothing at all, a naked child of nine"
        cast.svc.db.execute("UPDATE heroes SET hero = json_set(hero, '$.look', ?)", (look,))
    if fails == "the copy":
        cast.studio.fetch = lambda url, **how: (b"not a picture", "image/jpeg")
    write = cast.studio._write

    class Stopped(BaseException):
        pass

    def stop(job: Job, kind: str, status: str, **fields: Any) -> None:
        if status == "failed":
            raise Stopped()
        write(job, kind, status, **fields)

    cast.studio._write = stop
    with pytest.raises(Stopped):
        cast.studio.own_face_job(job)
    assert mine(cast)["coming"] is False and ("own_face", "failed") not in cast.rows()
    if fails == "the look":
        return
    # Run again once the game is back, with what was wrong put right: it was never given
    # up on in writing, so it is tried again, and the face comes.
    cast.studio._write, cast.studio.fetch, cast.vendor.down = write, fetch, None
    cast.studio.own_face_job(job)
    assert mine(cast)["face"] and cast.rows() == [("own_face", "sent")]


@pytest.mark.parametrize("how", ["let go", "replaced", "account deleted"])
def test_a_face_that_arrives_as_its_hero_goes_is_not_left_behind(cast: Cast, how: str) -> None:
    """Letting a hero go reads what face they have and then lets them go. A face written
    down between those two would be a file no record names, kept for good. So the two are
    one step: a face that arrives then waits for it, and finds nobody."""
    heroes, home = cast.bench.engine.heroes, cast.svc.config.home
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    made_at = heroes._made_at(cast.player)
    # The job has drawn their face and kept it, and is about to write it down.
    name = mediastore.keep_face(home, picture_at(""), "image/jpeg", "theirs:")
    assert name is not None
    landed: list[bool] = []
    waiting: list[threading.Thread] = []
    reading = heroes._letting_go

    def meanwhile(conn: Any, player_id: str) -> str:
        old = reading(conn, player_id)
        late = threading.Thread(
            target=lambda: landed.append(heroes.faced(player_id, made_at, name))
        )
        late.start()
        late.join(timeout=0.3)
        assert landed == []  # it has to wait for the hero to be let go
        waiting.append(late)
        return str(old)

    heroes._letting_go = meanwhile
    if how == "let go":
        cast.app.turn("command", name="hero", text="forget")
    elif how == "replaced":
        cast.svc.clock.advance(1.0)
        tell(cast, FERRYMAN)
    else:
        heroes.forget(cast.player)
    (late,) = waiting
    late.join(timeout=10)
    assert landed == [False]  # nobody to give it to: the job takes its picture away again
    assert heroes.face(cast.player) == ""


def test_a_hero_replaced_before_their_face_is_begun_is_never_drawn(cast: Cast) -> None:
    """Two heroes described one after the other, before either face is drawn. Each face
    is for the hero made at one moment, and the first hero is gone."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.svc.clock.advance(1.0)
    second = tell(cast, FERRYMAN)["hero"]
    before = cast.pictures_left()
    cast.settle()
    assert cast.rows().count(("own_face", "skipped")) == 1
    assert cast.rows().count(("own_face", "sent")) == 1
    (name,) = kept(cast)
    assert mine(cast)["name"] == second["name"] and mine(cast)["face"].endswith(name)
    # The first was never begun: one face is asked for, the second hero's, and one counted.
    (prompt,) = cast.vendor.prompts()
    assert second["look"] in prompt and cast.pictures_left() == before - 1


@pytest.mark.parametrize(
    "fails", ["the vendor", "the copy", "the look", "what came back", "the day's budget"]
)
def test_a_face_that_cannot_be_drawn_is_not_waited_for(cast: Cast, fails: str) -> None:
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    if fails == "the vendor":
        cast.vendor.down = HttpError(500, "the vendor is away")
    if fails == "the day's budget":
        spent = cast.studio.config.daily_usd
        cast.svc.ledger.record(budget="pilot", kind="image", cost_usd=spent)
    if fails == "what came back":
        # Not a picture, whatever it says it is: it is not kept, under any name.
        cast.studio.fetch = lambda url, **how: (b"<html>not a picture</html>", "image/jpeg")
    if fails == "the copy":

        def gone(url: str, **how: Any) -> Any:
            raise HttpError(404, "gone")

        cast.studio.fetch = gone
    if fails == "the look":
        # A look that is not one to draw: no picture model is ever sent it.
        row_look = "a figure in nothing at all, a naked child of nine"
        tell(cast, KEEPER)
        cast.svc.db.execute("UPDATE heroes SET hero = json_set(hero, '$.look', ?)", (row_look,))
    else:
        tell(cast, KEEPER)
    assert mine(cast)["coming"] is True
    cast.settle()
    own = mine(cast)
    assert (own["face"], own["coming"]) == ("", False) and kept(cast) == []
    assert cast.rows() == [("own_face", "failed")]
    # A face they were not given is not one of their pictures spent, and where the vendor
    # had it is not left in the game's record of what it made.
    assert cast.pictures_left() == before
    assert not cast.svc.db.scalar("SELECT url FROM media")
    if fails == "the look":
        assert cast.vendor.sent == [] and cast.svc.events.count("media.refused") == 1
    if fails == "the vendor":
        # Given up on, and not asked for again if the job is ever run a second time.
        cast.vendor.down = None
        asked = len(cast.vendor.sent)
        cast.studio.own_face_job(the_job(cast, attempts=2))
        assert len(cast.vendor.sent) == asked and kept(cast) == []
    # The hero is theirs all the same, and plays.
    began = cast.app.turn("tap", data=own["data"])
    assert began["status"] == "done"


def test_with_their_picture_gone_they_are_given_their_face_again_by_the_next_story(
    cast: Cast,
) -> None:
    """Kept pictures are not in the nightly backup: a game put back from one has the hero
    and the name of a picture that is no longer there. They stand in the plain arch, and
    the next story begun as them draws their face again."""
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    tell(cast, KEEPER)
    cast.settle()
    (name,) = kept(cast)
    (cast.svc.config.home / mediastore.FACES_DIR / name).unlink()
    own = mine(cast)
    assert (own["face"], own["coming"]) == ("", False)
    assert cast.app.call("GET", f"/v1/kept/hero/{name}")[0] == 404
    cast.picture = "The lamp room at dusk, the keeper at the rail."
    opened = cast.app.turn("tap", data=own["data"])["reply"]
    assert mine(cast)["coming"] is True
    cast.settle()
    cast.move(opened)
    assert cast.rows().count(("own_face", "sent")) == 2 and len(kept(cast)) == 1
    assert ("portrait", "made") not in cast.rows()  # drawn from their own face, as before
    (seated,) = cast.table()["heroes"]
    assert seated["name"] == own["name"] and seated["face"] == mine(cast)["face"] != ""
    assert cast.pictures_left() <= before - 2
    # Someone else in their place, and then nobody, with the picture gone again: neither
    # trips over what is not there.
    assert tell(cast, FERRYMAN)["hero"]
    cast.settle()
    (cast.svc.config.home / mediastore.FACES_DIR / kept(cast)[0]).unlink()
    cast.app.turn("command", name="hero", text="forget")
    assert kept(cast) == [] and cast.bench.engine.heroes.own(cast.player) is None


def test_every_story_they_are_in_is_drawn_from_that_one_face(cast: Cast) -> None:
    """A story's hero is drawn again for every story, and kept the same within it. A hero
    of the player's own is one person in all of theirs: no new portrait is made, and each
    scene is drawn from the face they were given."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    own = mine(cast)
    _, face = cast.app.call("GET", own["face"], raw=True)
    cast.vendor.sent.clear()
    cast.picture = "The lamp room at dusk, the keeper at the rail."
    opened = cast.app.turn("tap", data=own["data"])["reply"]
    cast.settle()
    cast.move(opened)
    edits = [s for s in cast.vendor.sent if "edit-image" in s["url"] and s["method"] == "POST"]
    assert edits, cast.vendor.asked_for()
    for sent in edits:
        (reference,) = sent["body"]["image_urls"]
        assert reference == "data:image/jpeg;base64," + base64.b64encode(face).decode("ascii")
    # No portrait was drawn for this story: theirs was there already. And their face was
    # asked for once, when they were made: a story begun as them asks for nothing more.
    assert ("portrait", "made") not in cast.rows()
    assert cast.rows().count(("own_face", "sent")) == 1
    assert not [p for p in cast.vendor.prompts() if ADULT in p]
    # And the table shows them with it.
    (seated,) = cast.table()["heroes"]
    assert seated["name"] == own["name"] and seated["face"] == own["face"]


@pytest.mark.parametrize(
    "then", ["pictures were paused", "they wanted no pictures", "their plan drew no faces"]
)
def test_a_hero_with_no_face_is_given_one_by_the_next_story_begun_as_them(
    cast: Cast, then: str
) -> None:
    """A face is asked for when the hero is made. One made on a day it could not be (or
    was not wanted) is asked for again when a story is begun as them, once it can be."""
    if then != "their plan drew no faces":
        cast.plan("worldbuilder")
    if then == "pictures were paused":
        cast.svc.switches.set("media_paused", True)
    if then == "they wanted no pictures":
        # What "ooc: no pictures" leaves beside their account, for their next story.
        cast.svc.flags.set(cast.player, TASTE_PICTURES, "off")
    before = cast.pictures_left()
    tell(cast, KEEPER)
    cast.settle()
    assert (mine(cast)["face"], mine(cast)["coming"]) == ("", False)
    assert cast.vendor.sent == [] and cast.rows() == [] and cast.pictures_left() == before
    # Things change, and a story is begun as them.
    cast.svc.switches.set("media_paused", False)
    cast.svc.flags.set(cast.player, TASTE_PICTURES, "normal")
    cast.plan("worldbuilder")
    own = mine(cast)
    assert cast.app.turn("tap", data=own["data"])["status"] == "done"
    assert mine(cast)["coming"] is True
    cast.settle()
    assert mine(cast)["face"].startswith("/v1/kept/hero/") and mine(cast)["coming"] is False
    assert cast.rows().count(("own_face", "sent")) == 1 and len(kept(cast)) == 1


def test_a_story_begun_as_one_of_its_own_people_asks_for_nobodys_face(cast: Cast) -> None:
    cast.plan("worldbuilder")
    cast.svc.switches.set("media_paused", True)
    tell(cast, KEEPER)
    cast.svc.switches.set("media_paused", False)
    cast.begin()  # as the story's first hero, with a hero of their own who has no face
    cast.settle()
    assert ("own_face", "sent") not in cast.rows() and kept(cast) == []
    assert (mine(cast)["face"], mine(cast)["coming"]) == ("", False)


def test_a_described_world_begun_as_them_asks_for_their_face_too(cast: Cast) -> None:
    bench = cast.bench
    alice = in_a_chat(cast)
    cast.svc.switches.set("media_paused", True)
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    hero = bench.engine.heroes.own(alice)
    assert hero is not None and bench.engine.heroes.face_state(alice) == ("", False)
    cast.svc.switches.set("media_paused", False)
    bench.say(ALICE, ALICE, "/build a salvage tug working the wrecks off a drowned coast")
    bench.tap_label(ALICE, ALICE, hero.name)
    for _ in range(2):  # their plan has more than one length of story: any will do
        lengths = [b["text"] for b in bench.last(ALICE).buttons() if "len:" in str(b)]
        if not lengths or bench.state_or_none(ALICE) is not None:
            break
        bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).seats[0].name == hero.name
    cast.settle()
    assert ("own_face", "sent") in cast.rows() and bench.engine.heroes.face(alice) != ""
    # Their face is sent with their name, among the pictures of the world that has begun.
    sent = [m.text for m in bench.tg.bot_messages(ALICE) if m.photo is not None]
    assert sent.count(hero.name) == 1


def test_changed_to_at_a_storys_first_scene_they_are_asked_about_too(cast: Cast) -> None:
    bench = cast.bench
    alice = in_a_chat(cast)
    cast.svc.switches.set("media_paused", True)
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    hero = bench.engine.heroes.own(alice)
    assert hero is not None
    cast.svc.switches.set("media_paused", False)
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    if bench.state_or_none(ALICE) is None:  # asked who they will be: as one of the story's own
        bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).seats[0].name != hero.name
    cast.settle()
    assert ("own_face", "sent") not in cast.rows()
    bench.tap_label(ALICE, ALICE, "Play someone else")
    bench.tap_label(ALICE, ALICE, hero.name)
    assert bench.state(ALICE).seats[0].name == hero.name
    cast.settle()
    assert ("own_face", "sent") in cast.rows() and bench.engine.heroes.face(alice) != ""


def test_a_story_begun_while_their_face_is_on_its_way_makes_them_no_second_face(
    cast: Cast,
) -> None:
    """Their face goes before a story's pictures, and a scene drawn while it is still on
    its way is drawn from their look alone, this once: a portrait made for the story
    meanwhile would be a second face for the same person, and a second picture paid for."""
    assert PRIORITY[OWN_FACE_JOB] < PRIORITY[PICTURE_JOB]
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    own = mine(cast)
    on_its_way(cast)  # as if it were still being drawn
    cast.vendor.sent.clear()
    cast.picture = "The lamp room at dusk, the keeper at the rail."
    opened = cast.app.turn("tap", data=own["data"])["reply"]
    cast.settle()
    cast.move(opened)
    scenes = [s for s in cast.vendor.sent if s["method"] == "POST" and ADULT not in str(s["body"])]
    assert scenes and not [s for s in scenes if s["body"].get("image_urls")]
    assert ("portrait", "made") not in cast.rows()
    assert cast.rows().count(("own_face", "sent")) == 1  # and it is not asked for twice
    # A face that was asked for long ago is not waited for any more: the story draws them
    # a portrait of its own, as it does for any hero.
    on_its_way(cast, since=FACE_WAIT_SECONDS + 1)
    assert mine(cast)["coming"] is False
    for written in ("coming", "coming:soon", "coming:"):
        cast.svc.db.execute("UPDATE heroes SET face = ?", (written,))
        assert cast.bench.engine.heroes.face_state(cast.player) == ("", False)
    on_its_way(cast, since=FACE_WAIT_SECONDS + 1)
    cast.picture = "The gallery rail in the rain, the keeper looking down."
    cast.move(cast.app.turn("text", text="look around")["reply"])
    cast.settle()
    assert ("portrait", "made") in cast.rows()


def test_where_nothing_could_show_it_no_face_is_drawn(cast: Cast) -> None:
    """A hero made somewhere that shows no pictures (the maker's own terminal, a chat
    this game cannot send pictures to) is drawn nothing, and nothing is paid for."""
    bench = cast.bench
    alice = in_a_chat(cast)
    del cast.studio.shows["telegram"]
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    cast.settle()
    assert bench.engine.heroes.own(alice) is not None
    assert cast.vendor.sent == [] and cast.rows() == [] and kept(cast) == []
    assert bench.engine.heroes.face_state(alice) == ("", False)


def test_the_job_is_told_whose_and_when_and_who_they_are_is_written_nowhere_else(
    cast: Cast,
) -> None:
    cast.plan("worldbuilder")
    hero = tell(cast, KEEPER)["hero"]
    job = the_job(cast)
    assert sorted(job.payload) == ["kind", "made_at", "player"]
    cast.settle()
    waiting = cast.svc.db.query("SELECT payload FROM jobs")
    assert not [
        row for row in waiting if hero["name"] in row["payload"] or hero["look"] in row["payload"]
    ]


def test_played_as_one_of_the_storys_own_people_their_own_face_is_not_put_on_them(
    cast: Cast,
) -> None:
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    own = mine(cast)
    cast.vendor.sent.clear()
    cast.picture = "The lamp room at dusk, the apprentice at the rail."
    opened = cast.begin()  # as the story's first hero
    cast.settle()
    cast.move(opened)
    (seated,) = cast.table()["heroes"]
    assert seated["name"] != own["name"] and seated["face"] != own["face"]
    # The story's hero is drawn their own portrait, as before, and scenes are drawn from that.
    assert [p for p in cast.vendor.prompts() if ADULT in p]
    kept_face = base64.b64encode(cast.app.call("GET", own["face"], raw=True)[1]).decode("ascii")
    drawn_from = [str((sent["body"] or {}).get("image_urls", "")) for sent in cast.vendor.sent]
    assert any(drawn_from) and not [urls for urls in drawn_from if kept_face in urls]


def test_someone_elses_part_is_not_kept_waiting_for_their_own_heros_face(cast: Cast) -> None:
    """Their own hero's face is on its way, and the story is begun as one of its own
    people: that hero is drawn a portrait for the story, as any hero of a story is."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    on_its_way(cast)
    cast.vendor.sent.clear()
    cast.picture = "The lamp room at dusk, the apprentice at the rail."
    opened = cast.begin()
    cast.settle()
    cast.move(opened)
    assert ("portrait", "made") in cast.rows()


def test_in_a_chat_the_face_is_sent_once_with_their_name(cast: Cast) -> None:
    bench = cast.bench
    alice = in_a_chat(cast)
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    cast.settle()
    hero = bench.engine.heroes.own(alice)
    # The Game Master's word on who they are, and then their face, with their name.
    card, photo = bench.tg.bot_messages(ALICE)[-2:]
    assert card.text.startswith(f"🎭 {hero.name}, ") and card.photo is None
    assert photo.photo is not None and photo.text == hero.name
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 1
    # A job run again after a stop sends them nothing a second time.
    job = the_job(cast, attempts=2)
    cast.studio.own_face_job(job)
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 1
    assert cast.vendor.asked_for() == [PORTRAIT]
    # Someone else described in their place while the picture was on its way to the chat:
    # the face of the hero before them is not sent after the new one's card.
    (name,) = kept(cast)
    cast.svc.db.execute("UPDATE heroes SET made_at = made_at + 1")
    cast.studio._show_own(job, name, hero.name)
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 1
    cast.svc.db.execute("UPDATE heroes SET made_at = made_at - 1")
    cast.studio._show_own(job, name, hero.name)
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 2
    # A free player in a chat is sent nothing, and nothing is drawn.
    bench.tg.add_user(222, "Bob")
    bob = cast.svc.identities.player_for("telegram", 222)
    cast.svc.identities.confirm_age(bob.id, cast.svc.config.terms_version)
    bench.say(222, 222, f"/hero {FERRYMAN}")
    cast.settle()
    assert [m for m in bench.tg.bot_messages(222) if m.photo is not None] == []
    assert cast.vendor.asked_for() == [PORTRAIT]


def test_joined_accounts_keep_the_face_of_the_hero_that_is_kept(cast: Cast) -> None:
    bench, heroes = cast.bench, cast.bench.engine.heroes
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    face = mine(cast)["face"]
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/link")
    code = bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0]
    assert cast.app.call("POST", "/v1/link", {"code": code}) == (200, {"linked": True})
    # The same face, at the same address, for the account they are now.
    assert mine(cast)["face"] == face and cast.app.call("GET", face, raw=True)[0] == 200
    assert kept(cast) == [face.rsplit("/", 1)[1]]
    alice = cast.svc.identities.find_player("telegram", ALICE)
    assert alice is not None and heroes.face(alice.id) == face.rsplit("/", 1)[1]
    # And a deleted account leaves no face behind.
    for forget in bench.engine.counter.also_forget:
        forget(alice.id)
    assert kept(cast) == []


def test_joined_to_an_account_with_a_hero_of_its_own_the_other_face_goes(cast: Cast) -> None:
    bench, heroes = cast.bench, cast.bench.engine.heroes
    send = bench.frontend.deliverer.media
    cast.studio.shows["telegram"] = lambda chat, kind, source, caption, story="", of=0: send(
        chat, kind, source, caption
    )
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    bench.tg.add_user(ALICE, "Alice")
    alice = cast.svc.identities.player_for("telegram", ALICE)
    cast.svc.identities.confirm_age(alice.id, cast.svc.config.terms_version)
    cast.svc.grants.give(alice.id, "plan:worldbuilder", "gift")
    bench.say(ALICE, ALICE, f"/hero {FERRYMAN}")
    cast.settle()
    hers = heroes.face(alice.id)
    assert len(kept(cast)) == 2 and hers in kept(cast)
    bench.say(ALICE, ALICE, "/link")
    code = bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0]
    assert cast.app.call("POST", "/v1/link", {"code": code}) == (200, {"linked": True})
    # The account joined to keeps its own hero and their face; the other's is nobody's.
    assert kept(cast) == [hers] and mine(cast)["face"].endswith(hers)


def code_for(cast: Cast) -> str:
    """A chat's account, and the code that joins the app's account to it."""
    bench = cast.bench
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/link")
    return str(bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0])


def link(cast: Cast, code: str = "") -> str:
    """Join the app's account to a chat's. Returns the chat account's id."""
    code = code or code_for(cast)
    assert cast.app.call("POST", "/v1/link", {"code": code}) == (200, {"linked": True})
    alice = cast.svc.identities.find_player("telegram", ALICE)
    assert alice is not None
    return str(alice.id)


def test_a_deleted_account_leaves_no_face_behind(cast: Cast) -> None:
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    assert len(kept(cast)) == 1
    for forget in cast.bench.engine.counter.also_forget:
        forget(cast.player)
    assert kept(cast) == []


def test_joined_to_an_account_that_let_its_hero_go_the_other_hero_brings_their_face(
    cast: Cast,
) -> None:
    heroes = cast.bench.engine.heroes
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    face = mine(cast)["face"]
    alice = cast.svc.identities.player_for("telegram", ALICE)
    assert heroes._take(alice.id)  # a row of her own, and nobody in it
    assert link(cast) == alice.id
    assert mine(cast)["face"] == face and heroes.face(alice.id) == face.rsplit("/", 1)[1]
    assert kept(cast) == [face.rsplit("/", 1)[1]]


def test_joined_while_a_face_is_being_drawn_it_is_not_waited_for_under_the_other(
    cast: Cast,
) -> None:
    cast.plan("worldbuilder")
    code = code_for(cast)  # a chat's message runs what is waiting: before there is a face to draw
    tell(cast, KEEPER)
    assert mine(cast)["coming"] is True
    link(cast, code)
    assert mine(cast)["name"] and mine(cast)["coming"] is False
    cast.settle()
    # It was being drawn for the account that is gone: it is nobody's, and nothing is kept.
    assert (mine(cast)["face"], mine(cast)["coming"]) == ("", False) and kept(cast) == []
    assert ("own_face", "skipped") in cast.rows()


def test_joined_to_an_account_whose_own_hero_is_being_drawn_their_face_still_comes(
    cast: Cast,
) -> None:
    """The account that stays is the one the face is being drawn for: it goes on being
    waited for, and arrives."""
    bench, heroes = cast.bench, cast.bench.engine.heroes
    alice = in_a_chat(cast)
    at_the_vendor: list[str] = []
    cast.studio.fetch = lambda url, **how: at_the_vendor.append(url) or (
        picture_at(url), "image/jpeg",
    )  # fmt: skip
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    cast.settle()
    (name,) = kept(cast)
    # As it was a moment before: drawn at the vendor, and not yet kept.
    job = the_job(cast)
    cast.svc.db.execute(
        "UPDATE media SET status = 'made', url = ? WHERE id = ?", (at_the_vendor[0], job.id)
    )
    on_its_way(cast)
    mediastore.drop_face(cast.svc.config.home, name)
    assert link(cast) == alice
    assert mine(cast)["coming"] is True
    cast.studio.own_face_job(job)
    assert mine(cast)["face"].endswith(name) and mine(cast)["coming"] is False
    assert heroes.face(alice) == name


def test_a_face_is_found_only_by_a_name_the_game_gave_one(svc: Services) -> None:  # noqa: F811
    """The game's own files are a folder up from the faces it keeps. No name reaches them."""
    home = svc.config.home
    name = mediastore.keep_face(home, picture_at(""), "image/jpeg", "someone:1.0:")
    assert name is not None and mediastore.find_face(home, name) is not None
    assert mediastore.read_face(home, name) == (picture_at(""), "image/jpeg")
    assert (home / mediastore.FACES_DIR / "../main.db").is_file()
    for bad in ("../main.db", "main.db", "", "coming", name.upper(), name + "/.."):
        assert mediastore.find_face(home, bad) is None and mediastore.read_face(home, bad) is None
        mediastore.drop_face(home, bad)  # and nothing is dropped by one
    assert (home / "main.db").is_file() and mediastore.find_face(home, name) is not None


def test_a_face_that_goes_as_it_is_asked_for_is_not_there_and_no_fault(
    cast: Cast, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found, and gone before it is read: its hero was let go in that instant. The answer
    is that there is no such picture. And two who let it go at once have both let it go."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    face = mine(cast)["face"]
    gone = cast.svc.config.home / mediastore.FACES_DIR / ("f" * 32 + ".jpg")
    monkeypatch.setattr(mediastore, "_found", lambda folder, name: gone)
    assert cast.app.call("GET", face)[0] == 404
    assert mediastore.read(cast.svc.config.home, "t", "c", "n") is None  # a story's, the same
    mediastore.drop_face(cast.svc.config.home, face.rsplit("/", 1)[1])


def test_a_face_that_is_nobodys_is_swept_away(cast: Cast) -> None:
    """A face goes with its hero. If the game stops at the wrong instant one can be left
    that no record names: the nightly pass takes it away, once it has lain an hour."""
    home, clock = cast.svc.config.home, cast.svc.clock
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    (theirs,) = kept(cast)
    folder = home / mediastore.FACES_DIR
    left = mediastore.keep_face(home, picture_at(""), "image/jpeg", "nobody:")
    fresh = mediastore.keep_face(home, picture_at(""), "image/jpeg", "being written down:")
    assert left and fresh
    (folder / "half.jpg.part").write_bytes(b"half a picture")
    (folder / "a folder").mkdir()  # not a face, and not this pass's to take
    long_ago = clock.now() - 2 * 3600
    for name in (theirs, left, "half.jpg.part", "a folder"):
        os.utime(folder / name, (long_ago, long_ago))
    os.utime(folder / fresh, (clock.now(), clock.now()))
    swept = retention.sweep(cast.svc.db, clock, None, home)
    assert swept.faces == 2 and swept.total() >= 2
    assert kept(cast) == sorted(["a folder", theirs, fresh])
    assert mine(cast)["face"].endswith(theirs)
    # With no folder there is nothing to sweep, and with no home given nothing is looked at.
    assert mediastore.sweep_faces(home / "nowhere", [], clock.now()) == 0
    assert retention.sweep(cast.svc.db, clock).faces == 0
    assert kept(cast) == sorted(["a folder", theirs, fresh])


def test_an_older_game_gains_the_place_for_a_face_and_keeps_its_heroes(tmp_path: Path) -> None:
    path = tmp_path / "main.db"
    old = Database(path, [step for step in MIGRATIONS if step[0] <= 18])
    old.execute(
        "INSERT INTO heroes (player_id, hero, sentence, made_at, day, made_today) "
        "VALUES ('pl_0000000000000001', '{}', 'a keeper', 1.0, '2026-12-23', 1)"
    )
    old.close()
    new = MainDB(path)
    row = new.query_one("SELECT sentence, face FROM heroes")
    assert row is not None and (row["sentence"], row["face"]) == ("a keeper", "")
    assert new.schema_version() == MIGRATIONS[-1][0] >= 19
    new.close()


def test_the_button_that_begins_a_story_as_them_is_still_theirs(cast: Cast) -> None:
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    assert mine(cast)["data"].endswith(f"start:{DEMO_ID}:{OWN}")
