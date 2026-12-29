"""A clip of the act a player tapped in a scene, kept for them.

Review 14, 28 December 2026: the maker asked for the clip of the act to be kept. The
vendor keeps no recording of a directed scene, so the scene's page records the seconds of
the act in the player's own browser and hands the file over as the scene ends. The game
makes it into a file a chat plays, sends it to the chat of whoever played, and keeps
nothing of it. The recordings handed over here are real ones (test_act_clip.py); Telegram
and the vendor are stood in for.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.api.front import AppFrontend
from paracosm.api.server import MAX_CLIP, ApiServer
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, load_config
from paracosm.media.act_clip import MAX_BYTES
from paracosm.media.walk import DONE, LIVE, WalkRefused, recent
from test_act_clip import SILENT, WITH_SOUND, kinds
from test_media import ALICE
from test_walk_decision import Finale, services
from test_walk_world import Travels

OWNER = 999
CAN = ["world", "directed"]  # what a page of today says it can show
WHAT = "3 seconds, 640 by 360, with sound"


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    made = services(tmp_path, home, clock)
    yield made
    made.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Finale:
    made = Finale(svc, tmp_path)
    made.walks.shows = frozenset(("keys", "world", "directed"))
    made.plan(ALICE, "architect")
    made.bench.tg.add_user(OWNER, "The maker")
    return made


def hand_over(port: int, data: bytes, token: str = "") -> tuple[int, Any]:
    """Send a file to the game's door as a scene's page does: the file itself, with the
    page's token as the request's own."""
    request = urllib.request.Request(  # noqa: S310
        f"http://127.0.0.1:{port}/v1/walk/clip", data=data, method="POST"
    )
    request.add_header("Content-Type", "video/mp4")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=40) as response:  # noqa: S310
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def films(stage: Any, chat: int) -> list[Any]:
    """The clips sent to a chat, in order."""
    return [m for m in stage.bench.tg.bot_messages(chat) if (m.media or "").startswith("video:")]


def tried(stage: Finale, *, tap: bool = True) -> str:
    """One of the maker's own tries, played to its end. Returns its page's token."""
    from paracosm.media.config import load_media
    from paracosm.media.walk import try_link

    stage.clock.advance(60)
    link = try_link(stage.svc.db, stage.svc.clock, load_media().act, "https://play.example")
    opened = stage.walks.open(link.split("#", 1)[1])
    page: str = opened["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture")
    if tap:
        stage.walks.act(page, 0)
    stage.walks.leave(page)
    stage.walk(DONE)
    return page


def test_the_page_is_asked_to_record_the_act_where_a_clip_can_be_kept(stage: Finale) -> None:
    from paracosm.media.config import load_media
    from paracosm.media.walk import try_link

    def asked() -> bool:
        stage.clock.advance(60)
        link = try_link(stage.svc.db, stage.svc.clock, load_media().act, "https://play.example")
        tap: dict[str, Any] = stage.walks.open(link.split("#", 1)[1])["tap"]
        return tap.get("clip") is True and ("clip" in tap)

    # The maker's own test scene is asked. (A player's is, in a chat of their own: below.)
    assert asked()
    # Where a player's game is somewhere a clip cannot be sent, nothing is recorded for it.
    stage.to_the_decision()
    assert stage.staged()
    secret = stage.secret()
    with stage.svc.db.tx() as conn:
        conn.execute(
            "UPDATE game_tables SET platform = 'app' WHERE id = ?", (stage.walk().table_id,)
        )
    assert "clip" not in stage.walks.open(secret)["tap"]
    # Set against it, nobody's page is asked: not the maker's either.
    stage.svc.config = replace(stage.svc.config, scenes_keep_clips=False)
    assert not asked()


def test_the_makers_own_act_is_sent_to_the_makers_chat_and_said_in_the_line(stage: Finale) -> None:
    page = tried(stage)
    assert films(stage, OWNER) == []
    assert stage.walks.clip(page, WITH_SOUND) == {"kept": True}
    [film] = films(stage, OWNER)
    assert film.text == "The act from your test scene, as it played."
    # What was sent is an ordinary video file, made of what the browser recorded.
    assert film.media == "video:upload:your-act.mp4"
    sent = list(stage.bench.tg.file_data.values())[-1]
    assert kinds(sent) == [b"ftyp", b"moov", b"mdat"]
    assert stage.walk().clip == f"sent: {WHAT}"
    assert recent(stage.svc.db)[0].endswith(
        f" Act 1 was tapped, 0 seconds in. A clip of the act was sent to your chat ({WHAT})."
    )


def test_one_clip_is_taken_for_one_scene(stage: Finale) -> None:
    page = tried(stage)
    assert stage.walks.clip(page, SILENT) == {"kept": True}
    with pytest.raises(WalkRefused) as again:
        stage.walks.clip(page, WITH_SOUND)
    assert (again.value.code, again.value.status) == ("no_clip", 409)
    assert len(films(stage, OWNER)) == 1
    assert stage.walk().clip == "sent: 3 seconds, 640 by 360, no sound"


def test_a_clip_is_of_an_act_that_was_tapped_in_a_scene_that_is_over(stage: Finale) -> None:
    # Nothing was tapped: there was no act to record.
    nothing = tried(stage, tap=False)
    with pytest.raises(WalkRefused) as refused:
        stage.walks.clip(nothing, WITH_SOUND)
    assert (refused.value.code, refused.value.status) == ("no_clip", 409)
    # A scene still playing has not been recorded to its end.
    from paracosm.media.config import load_media
    from paracosm.media.walk import try_link

    stage.clock.advance(60)
    link = try_link(stage.svc.db, stage.svc.clock, load_media().act, "https://play.example")
    page = stage.walks.open(link.split("#", 1)[1])["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture")
    stage.walks.act(page, 1)
    stage.walk(LIVE)
    with pytest.raises(WalkRefused) as early:
        stage.walks.clip(page, WITH_SOUND)
    assert early.value.code == "no_clip" and stage.walk().clip is None
    # Handed over long after the scene, it is nobody's clip any more.
    stage.walks.leave(page)
    stage.clock.advance(601)
    with pytest.raises(WalkRefused) as late:
        stage.walks.clip(page, WITH_SOUND)
    assert late.value.code == "no_clip" and stage.walk().clip is None
    # Nobody without the page's own token hands anything over.
    with pytest.raises(WalkRefused) as nobody:
        stage.walks.clip("not-a-token", WITH_SOUND)
    assert nobody.value.status == 401
    assert films(stage, OWNER) == []


def test_what_is_not_a_clip_is_turned_away_and_said_to_the_maker(stage: Finale) -> None:
    page = tried(stage)
    with pytest.raises(WalkRefused) as refused:
        stage.walks.clip(page, b"<html>not a video</html>")
    assert (refused.value.code, refused.value.status) == ("not_a_clip", 422)
    assert films(stage, OWNER) == [] and stage.walk().clip == "bad"
    assert recent(stage.svc.db)[0].endswith(
        " Its page handed over a recording that was not a clip the game could send."
    )
    # And that was its one hand-over: a good file after it is not taken either.
    with pytest.raises(WalkRefused):
        stage.walks.clip(page, WITH_SOUND)
    assert films(stage, OWNER) == []


def test_a_clip_with_no_chat_to_go_to_is_said_to_have_been_recorded(
    stage: Finale, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage.svc.config = replace(stage.svc.config, owner_telegram_id=None)
    page = tried(stage)
    # Nothing is sent anywhere: a clip with nobody's chat to go to is not sent to "nobody".
    asked: list[Any] = []
    sender = stage.bench.engine.deliverers["telegram"]
    monkeypatch.setattr(sender, "film", lambda *given: asked.append(given) or True)
    assert stage.walks.clip(page, WITH_SOUND) == {"kept": False}
    assert asked == []
    assert stage.walk().clip == f"unsent: {WHAT}"
    assert recent(stage.svc.db)[0].endswith(
        f" A clip of the act was recorded ({WHAT}), and was not sent to a chat."
    )


def test_nothing_is_taken_where_no_clip_is_kept(stage: Finale) -> None:
    # Clips were set against after the scene's page had been told to record: what it
    # recorded is not taken.
    page = tried(stage)
    stage.svc.config = replace(stage.svc.config, scenes_keep_clips=False)
    with pytest.raises(WalkRefused) as refused:
        stage.walks.clip(page, WITH_SOUND)
    assert (refused.value.code, refused.value.status) == ("no_clip", 409)
    assert films(stage, OWNER) == [] and stage.walk().clip is None


def test_a_clip_telegram_does_not_take_is_not_sent_twice(stage: Finale) -> None:
    page = tried(stage)
    stage.bench.tg.fail_next("sendVideo", "server")
    assert stage.walks.clip(page, WITH_SOUND) == {"kept": False}
    assert films(stage, OWNER) == [] and stage.walk().clip == f"unsent: {WHAT}"
    # One whose fate is not known is not sent again either: a clip twice is worse than none.
    again = tried(stage)
    stage.bench.tg.fail_next("sendVideo", "timeout_after")
    assert stage.walks.clip(again, WITH_SOUND) == {"kept": False}
    assert len(films(stage, OWNER)) == 1


def test_a_players_act_reaches_their_own_chat_behind_what_the_story_tells_there(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged()
    opened = stage.walks.open(stage.secret())
    assert opened["tap"]["clip"] is True  # a player in a chat of their own is asked to record
    page = opened["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture")
    stage.walks.act(page, 0)
    stage.bench.pump()
    stage.pass_time(22, page=page)
    stage.walk(DONE)
    told = len(stage.bench.tg.bot_messages(ALICE))
    assert stage.walks.clip(page, WITH_SOUND) == {"kept": True}
    [film] = films(stage, ALICE)
    assert film.text == "Your last act, as it played."
    # It comes after everything the story had to say of the choice, and the maker's chat
    # is sent nothing of a player's.
    assert stage.bench.tg.bot_messages(ALICE).index(film) == told
    assert films(stage, OWNER) == []
    assert recent(stage.svc.db)[0].endswith(
        f" A clip of the act was sent to its player's chat ({WHAT})."
    )


def test_a_walked_scene_has_no_act_to_keep_a_clip_of(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    walked = Travels(services(tmp_path, home, clock, at="ending"), tmp_path)
    walked.plan(ALICE, "architect")
    opened = walked.walks.open(walked.ready())
    assert "tap" not in opened
    page = opened["token"]
    walked.walks.enter(page, CAN)
    walked.walks.beat(page, live=True, at="picture")
    walked.walks.leave(page)
    with walked.svc.db.tx() as conn:  # even one that says an act was tapped in it
        conn.execute("UPDATE walks SET deed = 0, deed_at = ?", (walked.clock.now(),))
    with pytest.raises(WalkRefused) as refused:
        walked.walks.clip(page, WITH_SOUND)
    assert refused.value.code == "no_clip"


def test_keeping_clips_is_a_setting_of_its_own(tmp_path: Path, home: Path) -> None:
    from paracosm.admin import settings

    assert "scenes.keep_clips" in settings.known()
    path = tmp_path / "plain.toml"
    path.write_text('[access]\nmode = "open"\n')
    assert load_config(path, home=home).scenes_keep_clips is True
    path.write_text('[access]\nmode = "open"\n[scenes]\nkeep_clips = false\n')
    assert load_config(path, home=home).scenes_keep_clips is False
    path.write_text('[access]\nmode = "open"\n[scenes]\nkeep_clips = "the good ones"\n')
    with pytest.raises(ConfigError, match="scenes.keep_clips"):
        load_config(path, home=home)


def test_a_page_hands_its_clip_over_as_the_file_itself_by_its_own_token(stage: Finale) -> None:
    page = tried(stage)
    api = ApiServer(AppFrontend(stage.svc, stage.bench.engine)).start()
    try:
        # Nobody without the page's token, and nothing larger than a clip can be.
        status, nobody = hand_over(api.port, WITH_SOUND)
        assert (status, nobody["error"]) == (401, "signed_out")
        # (It is turned away on what the request says of its own size, before a byte of
        # the file is read.)
        door = http.client.HTTPConnection("127.0.0.1", api.port, timeout=20)
        door.putrequest("POST", "/v1/walk/clip")
        door.putheader("Authorization", f"Bearer {page}")
        door.putheader("Content-Type", "video/mp4")
        door.putheader("Content-Length", str(MAX_CLIP + 1))
        door.endheaders()
        answer = door.getresponse()
        assert (answer.status, json.loads(answer.read())["error"]) == (413, "too_large")
        door.close()
        assert MAX_CLIP == MAX_BYTES
        status, kept = hand_over(api.port, WITH_SOUND, page)
        assert (status, kept) == (200, {"kept": True})
        assert len(films(stage, OWNER)) == 1
        status, again = hand_over(api.port, WITH_SOUND, page)
        assert (status, again["error"]) == (409, "no_clip")
    finally:
        api.stop()
