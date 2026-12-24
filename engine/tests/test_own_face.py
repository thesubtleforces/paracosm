"""The face of a hero a player made of a sentence.

The maker's answer to Review 8 (23 December): drawn once when the hero is made, for the
plans that keep characters recognisable, and used in every story after. Free players keep
the plain arch.
"""

from __future__ import annotations

import base64
import json
import secrets
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services
from paracosm.core.heroes import COMING, OWN
from paracosm.core.jobs import Job
from paracosm.game.demo import DEMO_ID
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
    assert asked.startswith("Gouache illustration on textured paper")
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


@pytest.mark.parametrize("why", ["let go", "no look", "no portrait in the price list"])
def test_with_nothing_to_draw_or_nobody_to_draw_for_nothing_is_drawn(cast: Cast, why: str) -> None:
    """A job that finds its hero let go before it began, or that has nothing to draw from,
    asks no picture model for anything, and spends none of the player's pictures."""
    cast.plan("worldbuilder")
    before = cast.pictures_left()
    tell(cast, KEEPER)
    if why == "let go":
        cast.app.turn("command", name="hero", text="forget")
    if why == "no look":
        cast.svc.db.execute("UPDATE jobs SET payload = json_remove(payload, '$.look')")
    if why == "no portrait in the price list":
        images = {k: v for k, v in cast.studio.config.images.items() if k != "portrait"}
        cast.studio.config = replace(cast.studio.config, images=images)
    cast.settle()
    assert cast.rows() == [("own_face", "skipped")]
    assert cast.vendor.sent == [] and cast.pictures_left() == before and kept(cast) == []
    # And nothing is waited for.
    assert cast.bench.engine.heroes.face(cast.player) == ""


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
    cast.settle()
    assert cast.rows().count(("own_face", "skipped")) == 1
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
    tell(cast, KEEPER)
    row = cast.svc.db.query_one("SELECT id, table_id, payload FROM jobs WHERE kind = 'own_face'")
    assert row is not None
    job = Job(id=row["id"], kind="own_face", table_id=row["table_id"],
              payload=json.loads(row["payload"]), priority=5, attempts=1)  # fmt: skip
    cast.settle()
    (name,) = kept(cast)
    asked = len(cast.vendor.sent)
    cast.studio.own_face_job(job)  # done already: nothing happens
    assert len(cast.vendor.sent) == asked and kept(cast) == [name]
    # Stopped after the picture was made and before it was kept: it is kept from where it
    # was made, and the vendor is not asked for another.
    cast.svc.db.execute("UPDATE media SET status = 'made' WHERE id = ?", (job.id,))
    cast.svc.db.execute("UPDATE heroes SET face = 'coming'")
    mediastore.drop_face(cast.svc.config.home, name)
    cast.studio.own_face_job(job)
    assert len(cast.vendor.sent) == asked and kept(cast) == [name]
    assert mine(cast)["face"].endswith(name)
    # And nothing is ever fetched from anywhere but the vendor's own hosts.
    fetched: list[str] = []
    cast.studio.fetch = lambda url, **how: fetched.append(url) or (picture_at(url), "image/jpeg")
    cast.svc.db.execute(
        "UPDATE media SET status = 'made', url = 'https://elsewhere.example/a.jpg' WHERE id = ?",
        (job.id,),
    )
    cast.svc.db.execute("UPDATE heroes SET face = 'coming'")
    cast.studio.own_face_job(job)
    assert fetched == [] and mine(cast)["coming"] is False and mine(cast)["face"] == ""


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
        cast.svc.db.execute(
            "UPDATE jobs SET payload = json_set(payload, '$.look', ?) WHERE kind = 'own_face'",
            (row_look,),
        )
    else:
        tell(cast, KEEPER)
    assert mine(cast)["coming"] is True
    cast.settle()
    own = mine(cast)
    assert (own["face"], own["coming"]) == ("", False) and kept(cast) == []
    assert cast.bench.engine.heroes.face(cast.player) != COMING
    assert cast.rows() == [("own_face", "failed")]
    if fails == "the look":
        assert cast.vendor.sent == [] and cast.svc.events.count("media.refused") == 1
    if fails == "the vendor":
        # Given up on, and not asked for again if the job is ever run a second time.
        cast.vendor.down = None
        asked = len(cast.vendor.sent)
        row = cast.svc.db.query_one("SELECT id, table_id, payload FROM jobs")
        assert row is not None
        cast.studio.own_face_job(
            Job(id=row["id"], kind="own_face", table_id=row["table_id"],
                payload=json.loads(row["payload"]), priority=5, attempts=2)
        )  # fmt: skip
        assert len(cast.vendor.sent) == asked and kept(cast) == []
    # The hero is theirs all the same, and plays.
    began = cast.app.turn("tap", data=own["data"])
    assert began["status"] == "done"


def test_with_their_picture_gone_they_are_who_they_were_without_it(cast: Cast) -> None:
    """Kept pictures are not in the nightly backup: a game put back from one has the hero
    and the name of a picture that is no longer there. They stand in the plain arch, a
    story draws them as it draws any hero, and they can be replaced or let go."""
    cast.plan("worldbuilder")
    tell(cast, KEEPER)
    cast.settle()
    (name,) = kept(cast)
    (cast.svc.config.home / mediastore.FACES_DIR / name).unlink()
    own = mine(cast)
    assert (own["face"], own["coming"]) == ("", False)
    assert cast.app.call("GET", f"/v1/kept/hero/{name}")[0] == 404
    cast.vendor.sent.clear()
    cast.picture = "The lamp room at dusk, the keeper at the rail."
    opened = cast.app.turn("tap", data=own["data"])["reply"]
    cast.settle()
    cast.move(opened)
    assert ("portrait", "made") in cast.rows()  # drawn for this story, as any hero is
    (seated,) = cast.table()["heroes"]
    assert seated["name"] == own["name"] and seated["face"] == ""
    # Someone else in their place, and then nobody: neither trips over what is not there.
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
    # No portrait was drawn for this story: theirs was there already.
    assert ("portrait", "made") not in cast.rows()
    assert not [p for p in cast.vendor.prompts() if ADULT in p]
    # And the table shows them with it.
    (seated,) = cast.table()["heroes"]
    assert seated["name"] == own["name"] and seated["face"] == own["face"]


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


def test_in_a_chat_the_face_is_sent_once_with_their_name(cast: Cast) -> None:
    bench = cast.bench
    bench.tg.add_user(ALICE, "Alice")
    send = bench.frontend.deliverer.media
    cast.studio.shows["telegram"] = lambda chat, kind, source, caption, story="", of=0: send(
        chat, kind, source, caption
    )
    alice = cast.svc.identities.player_for("telegram", ALICE)
    cast.svc.identities.confirm_age(alice.id, cast.svc.config.terms_version)
    cast.svc.grants.give(alice.id, "plan:worldbuilder", "gift")
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    cast.settle()
    hero = bench.engine.heroes.own(alice.id)
    # The Game Master's word on who they are, and then their face, with their name.
    card, photo = bench.tg.bot_messages(ALICE)[-2:]
    assert card.text.startswith(f"🎭 {hero.name}, ") and card.photo is None
    assert photo.photo is not None and photo.text == hero.name
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 1
    # A job run again after a stop sends them nothing a second time.
    row = cast.svc.db.query_one("SELECT id, table_id, payload FROM jobs WHERE kind = 'own_face'")
    assert row is not None
    cast.studio.own_face_job(
        Job(id=row["id"], kind="own_face", table_id=row["table_id"],
            payload=json.loads(row["payload"]), priority=5, attempts=2)
    )  # fmt: skip
    assert len([m for m in bench.tg.bot_messages(ALICE) if m.photo is not None]) == 1
    assert cast.vendor.asked_for() == [PORTRAIT]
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
    assert alice is not None and heroes.face_file(alice.id) is not None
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
    assert mine(cast)["face"] == face and heroes.face_file(alice.id) is not None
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
    bench.tg.add_user(ALICE, "Alice")
    alice = cast.svc.identities.player_for("telegram", ALICE)
    cast.svc.identities.confirm_age(alice.id, cast.svc.config.terms_version)
    cast.svc.grants.give(alice.id, "plan:worldbuilder", "gift")
    bench.say(ALICE, ALICE, f"/hero {KEEPER}")
    cast.settle()
    (name,) = kept(cast)
    # As it was a moment before: drawn at the vendor, and not yet kept.
    row = cast.svc.db.query_one("SELECT id, table_id, payload FROM jobs WHERE kind = 'own_face'")
    assert row is not None
    job = Job(id=row["id"], kind="own_face", table_id=row["table_id"],
              payload=json.loads(row["payload"]), priority=5, attempts=1)  # fmt: skip
    cast.svc.db.execute("UPDATE media SET status = 'made' WHERE id = ?", (job.id,))
    cast.svc.db.execute("UPDATE heroes SET face = 'coming'")
    mediastore.drop_face(cast.svc.config.home, name)
    assert link(cast) == alice.id
    assert mine(cast)["coming"] is True
    cast.studio.own_face_job(job)
    assert mine(cast)["face"].endswith(name) and mine(cast)["coming"] is False
    assert heroes.face_file(alice.id) is not None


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
