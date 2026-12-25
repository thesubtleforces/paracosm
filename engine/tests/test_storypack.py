"""One of the maker's own stories, packed for whoever builds the game: `paracosm story`.

The maker played a story on their own machine and said what was wrong with it: scenes
that stopped making sense, people in the pictures who were not the people in the story, a
clip in which nothing happened. Whoever builds the game had never seen that story, and
mended what could be found by playing others. A pack is the story itself, in one file.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.admin import cli, storypack
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.pacing import Direction, steered
from paracosm.media import faces, maps
from paracosm.media.config import load_media
from paracosm.store import mediastore
from paracosm.store.tables import TurnRow, table_folder
from paracosm.telegram import client as telegram
from paracosm.telegram.client import (
    BotAPI,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    Upload,
    fetch_file,
)
from paracosm.telegram.standin import StandIn
from test_media import ALICE, BOB, STARTER_BYTES, Table

TYPED = "I look closely at the bell rope"
PNG = b"\x89PNG\r\n\x1a\n still at the vendor that made it"


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    """A game whose maker is Alice."""
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = {ALICE}\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def table(svc: Services, tmp_path: Path) -> Table:
    table = Table(svc, tmp_path)
    table.plan(ALICE, "worldbuilder")
    return table


def play(table: Table, user: int = ALICE, turns: int = 40) -> None:
    """A story played to its end, or for some turns: taps, and one move in words."""
    table.begin(user)
    bench = table.bench
    bench.pump()
    for n in range(turns):
        state = bench.state_or_none(user)
        if state is None or state.ended:
            return
        if n == 2:
            bench.say(user, user, TYPED)
        else:
            bench.tap(user, user, 0)
        bench.pump()
    assert turns < 40, "the story did not end"


def sent_back(table: Table) -> storypack.Fetch:
    return lambda name: fetch_file(table.bench.tg, name)


def unpacked(pack: storypack.Pack) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(pack.data)) as held:
        return {name: held.read(name) for name in held.namelist()}


def lines(files: dict[str, bytes], name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in files[name].decode().splitlines()]


WORDS = (".txt", ".json", ".jsonl")


def words(files: dict[str, bytes]) -> dict[str, str]:
    """Everything in a pack that is not a picture."""
    return {name: data.decode() for name, data in files.items() if name.endswith(WORDS)}


def pictures(files: dict[str, bytes]) -> list[str]:
    """The pictures and clips in a pack: all that is not words."""
    return [name for name in files if not name.endswith(WORDS)]


# -- what a pack holds -----------------------------------------------------------------------------


def test_a_story_is_packed_as_it_was_read_with_what_stood_behind_each_scene(
    table: Table, svc: Services
) -> None:
    play(table)
    (story,) = storypack.own_stories(svc)
    pack = storypack.build(svc, story, sent_back(table))
    files = unpacked(pack)
    assert re.fullmatch(r"paracosm-story-the-drowned-light-2027\d{4}-\d{4}\.zip", pack.name)
    assert pack.title == "The Drowned Light" and pack.turns == table.bench.state(ALICE).turn
    assert {"READ-ME.txt", "story.txt", "turns.jsonl", "state.json", "plan.json",
            "rolls.jsonl", "media.jsonl", "events.jsonl"} <= set(files)  # fmt: skip
    assert "walk.json" not in files  # nobody stepped into this one

    # As it was read: the move, the roll's line, the scene, the line under it, the choices.
    read = files["story.txt"].decode()
    # In the order a chat shows them: where the scene is, the scene, and under it who the
    # player is and what they are after. (These were left out, and the pack then read as
    # if nobody had been told who they were.)
    opened = (
        "== 1 "
        + "=" * 60
        + "\n> tapped a button\n\n📍 The foot of the lighthouse stair\nRain comes"
    )
    assert read.startswith(opened)
    assert "\n\n🎭 You are Mira Voss, the keeper's apprentice. " in read
    assert (
        "\n\n🎯 Goal: Relight the lamp before the supply ship reaches the reef.\n\n[Chapter 1"
        in read
    )
    assert "\n> tapped: Climb to the lamp room\n🎲 Climb to the lamp room: needed " in read
    assert f"\n> typed: {TYPED}\n🎲 " in read
    assert "\n[Chapter 1 of 3 · 0 of 2 lamp faults found · 3 hours until the ship reaches" in read
    assert "\nIf it goes wrong: choice 1 gets you hurt · choice 2 costs you time\n" in read
    assert "\n  🧗 Climb to the lamp room · 70% · risks harm\n" in read
    assert "\n  🎒 Pick up the keeper's lantern\n" in read  # a choice that cannot fail
    # What the game said unasked is marked as that, and an address in it is not kept.
    assert "\n(said by the game, unasked)\n\n🎴 A card to pass on" in read
    assert "<an address at t.me>" in read

    # Behind each scene: how the move was ruled and rolled, and which model answered.
    turns = lines(files, "turns.jsonl")
    assert [turn["scene"] for turn in turns] == list(range(1, len(turns) + 1))
    typed = next(turn for turn in turns if turn["move"]["kind"] == "typed")
    assert typed["move"]["text"] == TYPED
    ruling = typed["behind"]["resolution"]
    assert ruling["check"]["source"] == "referee" and ruling["roll"]["dc"] > 0
    assert [call["role"] for call in typed["calls"]] == ["referee", "narrator"]
    assert typed["calls"][0]["model"] == "fake" and typed["calls"][0]["tokens_in"] > 0
    assert typed["at"] < typed["written_at"] <= typed["shown_at"]
    tapped = next(turn for turn in turns if turn["behind"].get("resolution", {}).get("check"))
    assert tapped["behind"]["resolution"]["check"]["source"] == "choice"
    assert [call["role"] for call in tapped["calls"]] == ["narrator"]
    assert tapped["reply"]["status_line"].startswith("Chapter 1 of 3")
    # How code steered each scene: nothing for an ordinary one, and what it did otherwise.
    steers = [turn["journal"]["steer"] for turn in turns if turn["journal"]]
    assert typed["journal"]["steer"] == {} and {"chapter_closed": True} in steers
    assert {"mode": "finale", "decisions": ["spared_brine"]} in steers
    assert steers[-1] == {"mode": "ending", "chapter_closed": True}
    # What a scene asked to have drawn, with the looks it was to be drawn from.
    asked = [each for turn in turns for each in turn["asked_for"]]
    assert asked[0]["payload"]["kind"] == "starter"
    assert any(each["payload"].get("looks", {}).get("Aldous Brine") for each in asked)

    # The story as it stands, its hidden plan, every roll, and what the game noted.
    assert json.loads(files["state.json"])["title"] == "The Drowned Light"
    assert json.loads(files["plan.json"])["truth"] == demo_spine().truth
    rolls = lines(files, "rolls.jsonl")
    assert rolls and {roll["committed_by"] for roll in rolls} == {"choice", "referee"}
    assert "story.chapter_closed" in [event["name"] for event in lines(files, "events.jsonl")]
    about = files["READ-ME.txt"].decode()
    assert about.startswith("The Drowned Light\n\nOne story of the maker's own, packed for")
    assert f"ended · {pack.turns} turns · played in Telegram." in about
    assert "it is not for posting\nanywhere public" in about and "Could not" not in about


def test_each_picture_is_packed_with_what_was_asked_of_whoever_made_it(
    table: Table, svc: Services
) -> None:
    """The maker said the people in the pictures were not the people in the story, and
    that a clip did nothing. What whoever drew each one was told is the first thing to
    look at, and it was not written down anywhere."""
    play(table)
    (story,) = storypack.own_stories(svc)
    asked_vendor: list[str] = []

    def made(url: str) -> bytes:
        asked_vendor.append(url)
        return PNG

    pack = storypack.build(svc, story, sent_back(table), made)
    files, media = unpacked(pack), lines(unpacked(pack), "media.jsonl")
    prompts = table.vendor.prompts()
    # The story's own picture, as it was handed to Telegram.
    starter = media[0]
    assert (starter["kind"], starter["status"], starter["scene"]) == ("starter", "sent", 1)
    assert starter["file"] == "pictures/01-starter.jpg" and files[starter["file"]] == STARTER_BYTES
    # A scene's picture: the very words its maker was sent, and the picture as shown.
    drawn = [m for m in media if m["kind"] == "consistent" and m["status"] == "sent"]
    assert len(drawn) >= 2 and [m["note"] for m in drawn] == prompts[1 : 1 + len(drawn)]
    for shown in drawn:
        assert shown["note"].startswith("Pen and ink drawing in full watercolour")
        assert re.fullmatch(r"pictures/\d\d-consistent\.bin", shown["file"])
        assert files[shown["file"]].startswith(b"fetched from https://")  # what Telegram held
        assert shown["cost_usd"] == 0.009 and shown["scene"] >= 2
    # The clip the story ended on, with what it was asked to show happening.
    clip = next(m for m in media if m["kind"] == "clip")
    assert clip["status"] == "sent" and clip["note"] == prompts[-1]
    assert "What was set in motion" in clip["note"] and clip["file"] in files
    # What was made and never sent is fetched from the vendor that made it: the hero's
    # portrait that scenes were drawn from, and the still the clip was made from.
    unsent = [m for m in media if m["status"] in ("made", "held")]
    assert [m["kind"] for m in unsent] == ["portrait", "consistent"]
    assert all(m["file"].endswith(".png") and files[m["file"]] == PNG for m in unsent)
    assert len(asked_vendor) == 2 and all("fal.media" in url for url in asked_vendor)
    assert pack.held == len(pictures(files)) and pack.missing == []
    assert pack.held == len([m for m in media if m["file"]]) + 3  # and two faces and a map

    # A picture Telegram no longer has is named, and the rest is packed all the same.
    gone = table.svc.db.scalar("SELECT handle FROM media WHERE kind = 'consistent' LIMIT 1")

    def one_gone(name: str) -> bytes:
        if name == gone:
            raise TelegramError("getFile", 400, "Bad Request: wrong file_id")
        return fetch_file(table.bench.tg, name)

    pack = storypack.build(svc, story, one_gone)
    (lost,) = pack.missing
    assert re.fullmatch(r"scene \d consistent: TelegramError", lost)
    files = unpacked(pack)
    assert f"Could not be fetched back:\n  {lost}\n" in files["READ-ME.txt"].decode()
    media = lines(files, "media.jsonl")
    assert [m["file"] for m in media if m["kind"] == "portrait"] == [None]  # no way to it
    assert len([m for m in media if m["file"]]) == len(drawn) + 1  # the starter, the clip
    # With nothing to fetch by, a pack is the words and what is kept on this machine.
    bare = storypack.build(svc, story)
    assert bare.missing == [] and not any(n.startswith("pictures/") for n in unpacked(bare))
    assert unpacked(bare)["story.txt"] == files["story.txt"]


def a_turn(seq: int, action: dict[str, Any], reply: dict[str, Any]) -> TurnRow:
    return TurnRow(
        id=f"tn_{seq:016x}", seq=seq, campaign_id="cp_1", action_id=f"a{seq}", player_id="pl_1",
        phase="delivered", action=action, work={}, reply=reply, outbox=[], outbox_done=True,
        delivery={}, created_at=0.0, committed_at=None, delivered_at=None,
    )  # fmt: skip


def test_every_kind_of_move_is_said_as_what_it_was() -> None:
    read = storypack.as_read(
        [
            a_turn(1, {"kind": "command", "text": "/sheet"}, {"text": " Your sheet. "}),
            a_turn(
                2, {"kind": "", "text": ""}, {"text": "A scene.", "choices": [{"label": "Go on"}]}
            ),
            a_turn(3, {"kind": "typed", "text": "  "}, {"text": "See https://example.com/x here."}),
        ]
    )
    assert read == (
        "== 1 " + "=" * 60 + "\n> command: /sheet\n\nYour sheet.\n\n"
        "== 2 " + "=" * 60 + "\n> a move\n\nA scene.\n  - Go on\n\n"
        "== 3 " + "=" * 60 + "\n> typed\n\nSee <an address at example.com> here.\n"
    )


def test_a_built_storys_first_message_is_packed_in_the_order_it_was_read() -> None:
    """The first message of a story built for its player: its name and what it says
    first, where the scene is, the scene, who they are and what they are after, the
    choices, and the line under them. A pack that left the first and the last of those
    out could not show that a story had opened with nothing said before its scene."""
    extra = {
        "title": "The Drowned Light",
        "premise": "You are the pilot off the supply ship. The lamp has gone dark.",
        "place": "The foot of the stair",
        "hero_line": "You are Tobias Kell.",
        "goal_line": "Goal: relight the lamp.",
    }
    reply = {
        "text": "Rain comes in sideways.",
        "extra": extra,
        "status_line": "Chapter 1 of 3",
        "choices": [{"label": "Climb", "emoji": "x"}],
        "hint": "Tap one.",
    }
    read = storypack.as_read([a_turn(1, {"kind": "", "text": ""}, reply)])
    assert read == (
        "== 1 " + "=" * 60 + "\n> a move\n\n"
        "The Drowned Light\nYou are the pilot off the supply ship. The lamp has gone dark.\n\n"
        "📍 The foot of the stair\nRain comes in sideways.\n\n"
        "You are Tobias Kell.\n\nGoal: relight the lamp.\n\n"
        "[Chapter 1 of 3]\n  x Climb\n\nTap one.\n"
    )


def test_two_pictures_of_one_kind_in_one_scene_are_both_packed(table: Table, svc: Services) -> None:
    """Two people met in one scene have a face drawn each."""
    play(table, turns=1)
    (story,) = storypack.own_stories(svc)
    with svc.db.tx() as conn:
        for n, at in ((1, 1800000100.0), (2, 1800000101.0)):
            conn.execute(
                "INSERT INTO media (id, table_id, campaign_id, seq, kind, status, handle, "
                "cost_usd, created_at, updated_at) VALUES (?, ?, ?, 2, 'face', 'sent', ?, 0, ?, ?)",
                (f"face:{n}", story.table_id, story.row.id, f"face-{n}", at, at),
            )
        # And two that belong to no scene: a map that can be fetched, a voice that cannot.
        for kind, at in (("map", 1800000102.0), ("voice", 1800000103.0)):
            conn.execute(
                "INSERT INTO media (id, table_id, campaign_id, kind, status, handle, cost_usd, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, 'sent', ?, 0, ?, ?)",
                (f"{kind}:1", story.table_id, story.row.id, kind, f"{kind}-1", at, at),
            )

    def fetch(name: str) -> bytes:
        if name == "voice-1":
            raise KeyError(name)
        return b"\xff\xd8\xff " + name.encode()

    pack = storypack.build(svc, story, fetch)
    files = unpacked(pack)
    assert files["pictures/01-face.jpg"].endswith(b"face-1")
    assert files["pictures/01-face-2.jpg"].endswith(b"face-2")
    assert files["pictures/00-map.jpg"].endswith(b"map-1") and pack.missing == ["voice: KeyError"]
    media = lines(files, "media.jsonl")
    assert [(m["scene"], m["file"]) for m in media if m["kind"] != "starter"] == [
        (1, "pictures/01-face.jpg"), (1, "pictures/01-face-2.jpg"),
        (None, "pictures/00-map.jpg"), (None, None),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("begins", "kind"),
    [
        (b"\xff\xd8\xff\xe0", "jpg"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
        (b"\x00\x00\x00\x18ftypmp42", "mp4"),
        (b"OggS\x00\x02", "ogg"),
        (b"fetched", "bin"),
    ],
)
def test_a_fetched_file_is_named_for_what_it_is(
    table: Table, svc: Services, begins: bytes, kind: str
) -> None:
    play(table, turns=1)
    (story,) = storypack.own_stories(svc)
    pack = storypack.build(svc, story, lambda name: begins + b" and the rest of it")
    assert f"pictures/01-starter.{kind}" in unpacked(pack)


def test_the_faces_the_map_and_the_kept_pictures_stand_beside_the_story(
    table: Table, svc: Services
) -> None:
    """The faces a player is shown are what the people in a scene's picture are held
    against, so they are packed under their people's names."""
    play(table, turns=2)
    (story,) = storypack.own_stories(svc)
    home, table_id, campaign = svc.config.home, story.table_id, story.row.id
    files = unpacked(storypack.build(svc, story))
    assert files["faces/aldous-brine.jpg"] == STARTER_BYTES == files["faces/nell-harrow.jpg"]
    assert files["map.jpg"] == STARTER_BYTES and not any(n.startswith("kept/") for n in files)

    # A face and a map drawn for this story alone are kept beside it, and found there.
    style, spine = demo_world().style, demo_spine()
    brine = next(person for person in spine.people if person.name == "Aldous Brine")
    face_file = faces.face_name(style, brine.look)
    drawn = faces.find(home / "worlds", DEMO_ID, face_file)
    charted = maps.find(home / "worlds", DEMO_ID, maps.map_name(style, spine.places))
    assert drawn is not None and charted is not None
    drawn.unlink()
    charted.unlink()
    own_face, own_map, opening = (STARTER_BYTES + bytes([n]) for n in (1, 2, 3))
    store = table.bench.store(ALICE)
    for key, data in ((f"{faces.KEPT_KEY}{campaign}:{face_file}", own_face),
                      (f"{maps.KEPT_KEY}{campaign}", own_map)):  # fmt: skip
        store.meta_set(key, mediastore.keep(home, table_id, campaign, data, "image/jpeg"))
    # And a picture kept for the story itself: the one it opened on, say.
    assert mediastore.keep(home, table_id, campaign, opening, "image/jpeg")
    files = unpacked(storypack.build(svc, story))
    assert files["faces/aldous-brine.jpg"] == own_face and files["map.jpg"] == own_map
    assert files["faces/nell-harrow.jpg"] == STARTER_BYTES
    # Each kept picture is packed once: the face and the map are not carried twice.
    assert [files[n] for n in sorted(files) if n.startswith("kept/")] == [opening]
    kept = mediastore.kept(home, table_id, campaign)
    assert kept == sorted(kept) and {p.read_bytes() for p in kept} == {own_face, own_map, opening}
    assert mediastore.kept(home, table_id, "cp_0000000000000000") == []
    assert mediastore.kept(home, table_id, "../" + campaign) == []  # no story's name
    # Only a whole picture is ever packed from this machine, whatever lies beside it.
    (kept[0].parent / "0000-notes.jpg").write_bytes(b"not a picture at all")
    assert len(mediastore.kept(home, table_id, campaign)) == 4
    files = unpacked(storypack.build(svc, story))
    assert [files[n] for n in sorted(files) if n.startswith("kept/")] == [opening]
    # A story whose plan is not written yet has no people and no map to show.
    unplanned = replace(story, row=replace(story.row, spine=None))
    files = unpacked(storypack.build(svc, unplanned))
    assert json.loads(files["plan.json"]) == {} and "map.jpg" not in files
    assert not any(name.startswith("faces/") for name in files)
    assert len([name for name in files if name.startswith("kept/")]) == 3


def test_a_scene_stepped_into_is_packed_without_its_pass_or_its_token(
    table: Table, svc: Services
) -> None:
    play(table)
    (story,) = storypack.own_stories(svc)
    player = svc.identities.find_player("telegram", ALICE)
    assert player is not None
    world = {
        "who": "A woman in a tarred coat",
        "aim": "The lamp stands at the far end.",
        "to_do": "Walk down the quay and light the lamp.",
        "deed": "Light the lamp",
    }
    written = {**world, "view": "see https://example.com/a?pass=not-to-carry", "token": "t"}
    table.bench.store(ALICE).meta_set(
        f"walk:{story.row.id}",
        json.dumps({"scene": written, "still": "https://v3b.fal.media/files/still.jpg"}),
    )
    with svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
            "cap_seconds, tries, pass_hash, page_hash, session_id, token, seconds, cost_usd, "
            "ended_reason, created_at, updated_at, page_step, page_in, page_did) "
            "VALUES ('wk_1', ?, ?, ?, 'maker', 'done', 60, 1, 'pass-hash-not-to-carry', "
            "'page-hash-not-to-carry', 'vendor-run-not-to-carry', 'page-token-not-to-carry', "
            "58.5, 0.41, 'time', 1800000000, 1800000070, 'picture', 'telegram', "
            "'dash,attack|Attack=3|')",
            (player.id, story.table_id, story.row.id),
        )
    pack = storypack.build(svc, story)
    walk = json.loads(unpacked(pack)["walk.json"])
    # The world as it was written: not where its still is, and no address inside it.
    assert walk["world"] == {**world, "view": "see <an address at example.com>"}
    assert walk["tries"] == [
        {"means": "maker", "status": "done", "cap_seconds": 60, "tries": 1, "seconds": 58.5,
         "cost_usd": 0.41, "ended_reason": "time", "created_at": 1800000000.0,
         "live_at": None, "updated_at": 1800000070.0,
         # What its page said of itself: how far it got, where it was opened, and what
         # its buttons did.
         "page_step": "picture", "page_why": None, "page_in": "telegram",
         "page_did": "dash,attack|Attack=3|",
         # And, for a scene at a story's last decision, which act was tapped and when.
         "model": None, "seq": None, "deed": None, "deed_at": None}
    ]  # fmt: skip
    assert walk["moment"] is None  # this story had a place to walk in, and no staged decision
    assert b"not-to-carry" not in b"".join(unpacked(pack).values())
    # A story's last decision, staged, is in the pack as it was written: its opening shot,
    # and the sentence the scene is told for each choice.
    moment = {
        "kind": "directed",
        "subject": "the keeper in the oilskin",
        "who": "a keeper",
        "asks": "Light it, or leave it dark?",
        "deeds": [
            {"label": "Light the lamp", "does": "The keeper lights it.", "key": "1"},
            {"label": "Leave it dark", "does": "The keeper turns away.", "key": "2"},
        ],
    }
    table.bench.store(ALICE).meta_set(
        f"act:{story.row.id}",
        json.dumps({"scene": moment, "still": "https://v3b.fal.media/files/m.jpg", "seq": 7}),
    )
    with svc.db.tx() as conn:
        conn.execute(
            "UPDATE walks SET model = 'reactor/happy-oyster-director', seq = 7, deed = 1, "
            "deed_at = 1800000030 WHERE id = 'wk_1'"
        )
    staged = json.loads(unpacked(storypack.build(svc, story))["walk.json"])
    assert staged["moment"] == moment and staged["world"] == walk["world"]
    assert (staged["tries"][0]["model"], staged["tries"][0]["seq"]) == (
        "reactor/happy-oyster-director", 7,
    )  # fmt: skip
    assert (staged["tries"][0]["deed"], staged["tries"][0]["deed_at"]) == (1, 1800000030.0)
    assert b"fal.media" not in b"".join(unpacked(storypack.build(svc, story)).values())
    # A world that cannot be read back loses nothing else: what became of each try stands.
    table.bench.store(ALICE).meta_set(f"walk:{story.row.id}", "not what was written")
    walk = json.loads(unpacked(storypack.build(svc, story))["walk.json"])
    assert walk["world"] is None and walk["tries"][0]["seconds"] == 58.5


def test_a_pack_says_nothing_of_who_anyone_is_and_holds_no_address(
    table: Table, svc: Services
) -> None:
    play(table)
    (story,) = storypack.own_stories(svc)
    said = words(unpacked(storypack.build(svc, story, sent_back(table), lambda url: PNG)))
    assert len(said) == 8
    for name, text in said.items():
        assert "http" not in text, name  # an address can be a way in
        assert "Alice" not in text, name  # the maker's name at Telegram
        assert not re.search(rf"(?<![\d.]){ALICE}(?![\d.])", text), name  # nor their account
        assert "file-" not in text, name  # nor Telegram's own names for what it was sent
    # Who somebody is on a platform is left out wherever it is found, however deep.
    told = {
        "chat_id": 5,
        "text": "see https://example.com/a?pass=secret now",
        "origin": {"a": 1},
        "deep": [{"user_id": 7, "token": "t", "kept": ("https://v3b.fal.media/x.jpg",)}],
    }
    assert storypack.scrubbed(told) == {
        "text": "see <an address at example.com> now",
        "deep": [{"kept": ["<an address at v3b.fal.media>"]}],
    }


def test_only_the_makers_own_stories_are_listed_and_the_newest_is_first(
    table: Table, svc: Services, clock: FakeClock
) -> None:
    assert storypack.own_stories(svc) == []  # the maker has not played yet
    play(table, BOB, turns=3)
    assert storypack.own_stories(svc) == []  # and a player's story is not the maker's
    play(table)
    clock.advance(3600)
    table.bench.say(ALICE, ALICE, "/new")
    table.bench.pump()
    table.bench.tap(ALICE, ALICE, 0)
    table.bench.pump()
    table.bench.answer_who(ALICE, ALICE)
    table.bench.pump()
    stories = storypack.own_stories(svc)
    assert [(story.row.status, story.platform) for story in stories] == [
        ("active", "telegram"), ("ended", "telegram"),
    ]  # fmt: skip
    bob = svc.identities.find_player("telegram", BOB)
    assert bob is not None
    assert {story.table_id for story in stories}.isdisjoint(
        svc.identities.private_tables_of(bob.id)
    )
    first, second = storypack.listing(stories)
    assert re.fullmatch(
        r"  1  The Drowned Light · 0 turns · open · 15 Jan 09:\d\d UTC · Telegram", first
    )
    assert re.fullmatch(
        r"  2  The Drowned Light · \d turns · ended · 15 Jan 08:\d\d UTC · Telegram", second
    )
    # Each pack is of the one story, though both were played at one table.
    newer_read, older_read = (
        unpacked(storypack.build(svc, story))["story.txt"].decode() for story in stories
    )
    assert f"> typed: {TYPED}" in older_read and f"> typed: {TYPED}" not in newer_read
    assert "== 2 " not in newer_read and "== 7 " in older_read
    # A story is dated by when it ended, whatever was done with it afterwards, and one
    # with no title yet still has a line and a file's name. So has a title in no letters
    # a file's name can carry, and a long one is cut short.
    ended = stories[1]
    later = replace(ended, row=replace(ended.row, updated_at=ended.when + 7200))
    assert later.when == ended.when and storypack.listing([later]) == [
        second.replace("  2  ", "  1  ")
    ]
    untitled = replace(
        ended, row=replace(ended.row, state={**ended.row.state, "title": "", "turn": 1})
    )
    assert storypack.listing([untitled])[0].startswith("  1  A story · 1 turn · ended · ")
    assert storypack.build(svc, untitled).name.startswith("paracosm-story-a-story-2027")
    assert storypack._slug("夜の鐘") == "story"
    long = "The Bridge at Karrow Ford: a tale of two banks a night"
    assert storypack._slug(long) == "the-bridge-at-karrow-ford-a-tale-of-two-banks-a"
    # What the game noted is packed for the one story, though both were at one table.
    newer, older = (
        lines(unpacked(storypack.build(svc, story)), "events.jsonl") for story in stories
    )
    assert [event["name"] for event in older].count("story.started") == 1
    assert [event["name"] for event in newer].count("story.started") == 1
    assert "story.chapter_closed" not in [event["name"] for event in newer]
    # A story played in the app is said to have been.
    in_app = replace(stories[0], platform="app")
    assert storypack.listing([in_app])[0].endswith(" UTC · the app")
    about = unpacked(storypack.build(svc, in_app))["READ-ME.txt"].decode()
    assert "active · 0 turns · played in the app." in about
    # A game that does not know its maker has nobody's stories to pack.
    owner = svc.config
    svc.config = replace(owner, owner_telegram_id=None)
    assert storypack.own_stories(svc) == []
    # And a table nothing is kept for is passed over, and is not made by the looking.
    svc.config = owner
    folder = table_folder(svc.config.home, stories[0].table_id)
    shutil.rmtree(folder)
    assert storypack.own_stories(svc) == [] and not folder.exists()


def test_a_pack_too_large_to_send_leaves_out_its_largest_pictures_and_says_which(
    table: Table, svc: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    fitted, left_out = storypack._fitted({"a": b"x" * 10, "b": b"y" * 5000, "c": b"z" * 40}, 60)
    assert fitted == {"a": b"x" * 10, "c": b"z" * 40} and left_out == ["b (4 KB)"]
    assert storypack._fitted({"a": b"x" * 10}, 10) == ({"a": b"x" * 10}, [])
    play(table, turns=2)
    (story,) = storypack.own_stories(svc)
    whole = storypack.build(svc, story, sent_back(table))
    assert whole.left_out == [] and whole.held == len(pictures(unpacked(whole))) >= 4
    said = sum(
        len(text.encode()) for name, text in words(unpacked(whole)).items() if name != "READ-ME.txt"
    )
    # Room for the words and one small picture more: the largest go first.
    monkeypatch.setattr(storypack, "MOST_BYTES", said + 90)
    pack = storypack.build(svc, story, sent_back(table))
    assert pack.held == 2 and len(pack.left_out) == whole.held - 2
    assert pack.left_out[0].startswith("pictures/") and pack.left_out[0].endswith(" (0 KB)")
    files = unpacked(pack)
    assert "story.txt" in files and len(pictures(files)) == 2
    about = files["READ-ME.txt"].decode()
    assert "Left out, to keep this one file small enough to send:\n  " + pack.left_out[0] in about


# -- the command ----------------------------------------------------------------------------------


def ask(svc: Services, action: str = "pack", number: int | None = None, keep: bool = False) -> int:
    return cli.cmd_story(argparse.Namespace(action=action, number=number, keep=keep), svc)


def test_one_command_packs_the_newest_story_and_the_bot_sends_it_to_the_maker(
    table: Table, svc: Services, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    tg, packs = table.bench.tg, svc.config.home / storypack.PACKS_DIR
    fetched: list[str] = []

    def at_vendor(url: str, *, max_bytes: int, timeout: float) -> tuple[bytes, str]:
        fetched.append(url)
        return PNG, "image/png"

    monkeypatch.setattr(storypack, "fetch_bytes", at_vendor)
    monkeypatch.setattr(cli, "BotAPI", lambda token, base="": tg)
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", "7000001:AAEthe_bots_own_token_0123456789")
    # Before there is anything to pack, it says so.
    assert ask(svc, "list") == 1
    assert "You have played no story here yet" in capsys.readouterr().out
    play(table)
    assert ask(svc, "list") == 0
    said = capsys.readouterr().out
    assert said.startswith("Your stories, newest first:\n  1  The Drowned Light · ")
    assert "paracosm story pack      packs the newest one you have played, and sends it" in said
    assert "paracosm story pack 2    packs the one numbered 2, and so on" in said

    assert ask(svc) == 0
    said = capsys.readouterr().out
    assert re.match(
        r"Packed “The Drowned Light”: \d turns, \d+ pictures and clips, 0\.0 MB\.\n", said
    )
    ((name, data),) = tg.documents.values()
    assert f"Sent to you in your chat with the bot, as one file: {name}\n" in said
    assert "do not post it anywhere public" in said and "on this machine" not in said
    assert name.startswith("paracosm-story-the-drowned-light-") and name.endswith(".zip")
    files = unpacked(storypack.Pack(name, data, "", 0, 0))
    assert f"> typed: {TYPED}" in files["story.txt"].decode()
    # Its pictures were fetched back from Telegram, and the unsent ones from the vendor.
    assert files["pictures/01-starter.jpg"] == STARTER_BYTES
    assert len(fetched) == 2 and all(load_media().from_vendor(url) for url in fetched)
    # It went to the maker's own chat, with a word on what it is, and nowhere else.
    (document,) = [m for m in tg.bot_messages(ALICE) if (m.media or "").startswith("document:")]
    assert document.text.startswith("The Drowned Light: the story packed for whoever builds")
    assert not packs.exists()  # sent, and so not left lying on this machine

    # Asked to, it is kept here as well, for nobody but the game's own user to read.
    assert ask(svc, keep=True) == 0
    kept = packs / sorted(n for n, _ in tg.documents.values())[-1]
    assert f"It is on this machine at {kept}\n" in capsys.readouterr().out
    assert kept.stat().st_mode & 0o777 == 0o600 and packs.stat().st_mode & 0o777 == 0o700
    assert zipfile.ZipFile(kept).read("story.txt") == files["story.txt"]
    kept.unlink()

    # A bot that cannot send it loses nothing: the file is kept here, and that is said.
    # So is what could not be fetched back, and what was left out to keep it small.
    tg.fail_next("sendDocument", "server")
    tg.fail_next("getFile", "server")
    said_before = sum(len(t.encode()) for n, t in words(files).items() if n != "READ-ME.txt")
    monkeypatch.setattr(storypack, "MOST_BYTES", said_before + 100)
    assert ask(svc) == 0
    said = capsys.readouterr().out
    assert "The bot could not send it to you (TelegramError)." in said and "Sent to you" not in said
    assert "\nCould not be fetched back: scene 1 starter: TelegramError.\n" in said
    assert re.search(
        r"\nLeft out, to keep it small enough to send: \S+ \(0 KB\)(; \S+ \(0 KB\))*\.\n", said
    )
    (left,) = packs.iterdir()
    assert f"It is on this machine at {left}\n" in said and len(tg.documents) == 2
    left.unlink()
    monkeypatch.setattr(storypack, "MOST_BYTES", 45 * 1024 * 1024)

    # Without a bot there is nothing to fetch pictures back by, and nobody to send it.
    monkeypatch.delenv("PARACOSM_BOT_TOKEN")
    assert ask(svc) == 0
    said = capsys.readouterr().out
    assert "Sent to you" not in said and "could not send" not in said
    (left,) = packs.iterdir()
    assert "pictures/01-starter.jpg" not in zipfile.ZipFile(left).namelist()
    assert len(tg.documents) == 2

    # A story that is not there, and a game that does not know its maker.
    assert ask(svc, number=2) == 1 and ask(svc, number=0) == 1
    assert "There is no story number 0: you have 1." in capsys.readouterr().out
    svc.config = replace(svc.config, owner_telegram_id=None)
    assert ask(svc) == 1
    assert "does not know who its maker is" in capsys.readouterr().out


def test_the_whole_command_over_the_wire_as_the_maker_runs_it(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """`paracosm story pack` from the top, with the real client and real HTTP requests to
    a stand-in Telegram: pictures fetched back by their names, and the pack sent as a
    file. The nearest thing to the maker's own machine that can be run here."""
    token = "7000001:AAEpack_command_token_that_is_long_enough_0123"
    standin = StandIn(token=token).start()
    settings = tmp_path / "paracosm.toml"
    settings.write_text(
        f'[access]\nmode = "open"\nowner_telegram_id = {ALICE}\n'
        f'[telegram]\napi_base = "{standin.base}"\n'
    )
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", token)
    monkeypatch.setattr(storypack, "fetch_bytes", lambda url, **limits: (PNG, "image/png"))
    services = build_services(load_config(settings, home=home), clock)
    try:
        table = Table(services, tmp_path)
        table.bench.tg.documents.clear()
        standin.telegram = table.bench.tg  # the story is played at the Telegram that is asked
        table.plan(ALICE, "worldbuilder")
        play(table)
        assert cli.main(["--config", str(settings), "--home", str(home), "story", "pack"]) == 0
        said = capsys.readouterr().out
        ((name, data),) = table.bench.tg.documents.values()
    finally:
        services.close()
        standin.stop()
    assert f"Sent to you in your chat with the bot, as one file: {name}\n" in said
    assert "Could not" not in said and "could not" not in said
    files = unpacked(storypack.Pack(name, data, "", 0, 0))
    assert f"> typed: {TYPED}" in files["story.txt"].decode()
    assert files["pictures/01-starter.jpg"] == STARTER_BYTES  # fetched back over the wire
    fetched = [m for m in lines(files, "media.jsonl") if m["file"]]
    assert len(fetched) == 6 and len(pictures(files)) == 9
    assert token not in said and token.encode() not in b"".join(files.values())


def test_a_story_begun_a_minute_ago_is_passed_over_for_the_newest_one_played(
    table: Table, svc: Services, clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    """The owner finished a story, tapped "Continue this story", and packed: what arrived
    was the story of a minute before, an opening with no move played in it."""
    packs = svc.config.home / storypack.PACKS_DIR

    def packed() -> list[str]:
        (left,) = packs.iterdir()
        name = left.name
        left.unlink()
        return [name, *capsys.readouterr().out.splitlines()]

    def begin_another() -> None:
        clock.advance(3600)
        table.bench.say(ALICE, ALICE, "/new")
        table.bench.pump()
        table.bench.tap(ALICE, ALICE, 0)
        table.bench.pump()
        table.bench.answer_who(ALICE, ALICE)
        table.bench.pump()

    play(table)
    begin_another()
    begin_another()  # and one more: two openings stand before the story that was played
    stories = storypack.own_stories(svc)
    assert [story.turns > 0 for story in stories] == [False, False, True]
    assert storypack.newest_played(stories) == 2
    assert ask(svc, keep=True) == 0
    name, said, *rest = packed()
    assert said == (
        "Story 1 (“The Drowned Light”) has nothing played in it yet, so this packs story 3, "
        "the newest you have played. `paracosm story pack 1` packs story 1."
    )
    assert re.match(r"Packed “The Drowned Light”: [1-9]\d* turns, ", rest[0])
    # Asked for by its number, the story of a minute ago is packed, and nothing is said of it.
    assert ask(svc, number=1, keep=True) == 0
    name, said, *rest = packed()
    assert said.startswith("Packed “The Drowned Light”: 0 turns, ")
    # With nothing played anywhere, the newest is all there is to pack.
    assert storypack.newest_played(stories[:2]) == 0 and storypack.newest_played([]) == 0


def test_the_command_is_one_word_and_packs_the_newest_played_unless_told_which() -> None:
    parser = cli.build_parser()
    listed = parser.parse_args(["story"])
    assert (listed.action, listed.number, listed.keep, listed.func) == (
        "list",
        None,
        False,
        cli.cmd_story,
    )
    packed = parser.parse_args(["story", "pack", "2", "--keep"])
    assert (packed.action, packed.number, packed.keep) == ("pack", 2, True)


# -- fetching back what the bot sent ---------------------------------------------------------------


def test_the_real_client_fetches_back_what_the_bot_sent_and_never_says_where_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file's address at Telegram holds the bot's token. The real client, a real HTTP
    request: the file comes back whole, and nothing that goes wrong names the address."""
    token = "7000001:AAEpack_test_token_that_is_long_enough_012345"
    standin = StandIn(token=token).start()
    try:
        standin.telegram.add_user(5, "Ada")
        client = BotAPI(token, standin.base)
        picture = STARTER_BYTES + bytes(range(256)) * 40
        sent = client.call("sendPhoto", {"chat_id": 5, "photo": Upload("a.jpg", picture)})
        file_id = sent["photo"][-1]["file_id"]
        assert fetch_file(client, file_id) == picture
        # A photo Telegram fetched from an address is held too, under its own name.
        by_address = client.call("sendPhoto", {"chat_id": 5, "photo": "https://example.com/b.jpg"})
        assert fetch_file(client, by_address["photo"][-1]["file_id"]).startswith(b"fetched from")
        # A file Telegram does not know, and a path that is no file's.
        with pytest.raises(TelegramError, match="invalid file_id"):
            fetch_file(client, "file-nobody-sent")
        with pytest.raises(TelegramError, match="download: 404") as unknown:
            client.download("sent/file-nobody-sent")
        assert token not in str(unknown.value) and standin.base not in str(unknown.value)
        asked = len(standin.telegram.calls)
        for path in ("../getMe", "sent/a b", "", "sent/../../x", "sent/" + "x" * 200):
            with pytest.raises(TelegramError, match="download: 400 not a file's path"):
                client.download(path)
        assert len(standin.telegram.calls) == asked
        # Somebody else's token fetches nothing.
        other = BotAPI("7000002:AAEsomebody_elses_token_that_is_long_enough_0", standin.base)
        with pytest.raises(TelegramError, match="download: 404"):
            other.download(f"sent/{file_id}")
        # Larger than a bot may fetch is an error, and not a longer wait.
        monkeypatch.setattr(telegram, "MAX_FETCH_BYTES", 100)
        with pytest.raises(TelegramError, match="larger than a bot may fetch"):
            fetch_file(client, file_id)
    finally:
        standin.stop()
    # And a Telegram that is away says only that.
    with pytest.raises(TelegramUnreachable) as away:
        client.download(f"sent/{file_id}")
    assert token not in str(away.value) and standin.base not in str(away.value)

    class NoPath:
        def call(self, method: str, params: Any = None, *, timeout: float = 15.0) -> Any:
            return {"file_id": "f"}  # as Telegram answers for a file too large to fetch

        def download(self, path: str, *, timeout: float = 30.0) -> bytes:
            raise AssertionError("there is nothing to fetch")

    with pytest.raises(TelegramError, match="gave no path"):
        fetch_file(NoPath(), "f")

    # A Telegram that does not answer in time, or drops the line, says which, and no more.
    def opens(error: BaseException) -> Any:
        def urlopen(request: Any, timeout: float = 0.0) -> Any:
            assert request.full_url.endswith(f"/file/bot{token}/sent/{file_id}")
            raise error

        return urlopen

    for error, kind in ((TimeoutError(), TelegramTimeout),
                        (urllib.error.URLError(TimeoutError()), TelegramTimeout),
                        (ConnectionResetError(), TelegramUnreachable)):  # fmt: skip
        monkeypatch.setattr(urllib.request, "urlopen", opens(error))
        with pytest.raises(kind) as failed:
            client.download(f"sent/{file_id}")
        assert token not in str(failed.value)


def test_only_the_vendors_own_address_is_ever_fetched(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, int]] = []

    def at_vendor(url: str, *, max_bytes: int, timeout: float) -> tuple[bytes, str]:
        asked.append((url, max_bytes))
        return PNG, "image/png"

    monkeypatch.setattr(storypack, "fetch_bytes", at_vendor)
    fetch = storypack.vendor_fetch(load_media().from_vendor)
    assert fetch("https://v3b.fal.media/files/a.png") == PNG
    for elsewhere in ("http://v3b.fal.media/a.png", "https://fal.media.example.com/a.png",
                      "https://example.com/a.png", "https://[not an address", ""):  # fmt: skip
        with pytest.raises(ValueError, match="not the vendor's own address"):
            fetch(elsewhere)
    assert asked == [("https://v3b.fal.media/files/a.png", storypack.MOST_ONE)]


# -- what the game now writes down as it plays -----------------------------------------------------


def test_how_a_scene_was_steered_is_written_only_where_it_was_out_of_the_ordinary() -> None:
    assert steered(Direction()) == {}
    assert steered(Direction(mode="finale", decisions=["spared_brine"], again=True)) == {
        "mode": "finale", "again": True, "decisions": ["spared_brine"],
    }  # fmt: skip
    assert steered(Direction(chapter_closed=True, pushed=True, overtaken=True)) == {
        "chapter_closed": True, "pushed": True, "overtaken": True,
    }  # fmt: skip
    assert steered(Direction(mode="ending")) == {"mode": "ending"}
