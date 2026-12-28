"""An ending's clip put into the ending's own picture: one photo that moves, where they
were two messages. Tried by the maker first, and never at the cost of the clip arriving."""

from __future__ import annotations

from typing import Any

import pytest

from helpers import make_bench
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config
from paracosm.core.actions import Action, Choice, Reply
from paracosm.strings import Catalogue
from paracosm.telegram.client import Bot, TelegramError, Upload
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.fake import FakeTelegram
from paracosm.telegram.frontend import LIVE_MAX_BYTES, TelegramFrontend, vendor_file
from paracosm.telegram.sender import PacedSender

ALICE = 111
PICTURE = "https://v3b.fal.media/files/ending.jpg"
CLIP = "https://v3b.fal.media/files/ending.mp4"
ENDING = Reply(kind="ending", text="The lamp turns again.", extra={"mark": "The end"})
SCENE = Reply(kind="scene", text="Wind.", choices=(Choice(key="1", label="Go on"),))


class Chat:
    """A chat of one with a deliverer in it, and a vendor whose files can be fetched."""

    def __init__(self, live: bool = True) -> None:
        self.clock = FakeClock()
        self.tg = FakeTelegram(self.clock)
        self.tg.add_user(ALICE, "Alice")
        self.deliverer = TelegramDeliverer(PacedSender(self.tg, self.clock), Catalogue())
        self.deliverer.wants = lambda kind, chat_id: live and kind == "live_endings"
        self.fetched: list[str] = []
        self.deliverer.fetch = self.fetch
        self.n = 0

    def fetch(self, address: str) -> bytes | None:
        self.fetched.append(address)
        return b"five seconds of film"

    def tell(self, reply: Reply) -> None:
        self.n += 1
        place = Bot(self.tg).send_message(ALICE, "…")["message_id"]
        action = Action(id=f"a{self.n}", platform="telegram", player_id="pl_1",
                        table_id="tb_1", kind="typed", origin={"chat_id": ALICE})  # fmt: skip
        self.deliverer.finish(action, self.n, {"chat_id": ALICE, "message_id": place}, reply)

    def show(self, kind: str, source: Any, caption: str = "") -> str | None:
        return self.deliverer.show(str(ALICE), kind, source, caption)

    def media(self) -> list[str]:
        return [m.media for m in self.tg.bot_messages(ALICE) if m.media]


def test_an_endings_clip_goes_into_the_endings_picture() -> None:
    chat = Chat()
    chat.tell(ENDING)
    assert chat.show("photo", PICTURE)
    assert chat.media() == [f"photo:{PICTURE}"]
    assert chat.show("video", CLIP) == ""  # shown, with no message of its own
    assert chat.media() == [f"live_photo:{PICTURE}+upload:ending.mp4"]
    assert chat.fetched == [CLIP]  # the moving half is handed over as a file
    call = [args for method, args in chat.tg.calls if method == "editMessageMedia"][-1]
    assert call["media"]["type"] == "live_photo" and call["media"]["media"] == "attach://clip"
    assert call["media"]["photo"] in chat.tg.files  # the picture, by Telegram's name for it
    assert isinstance(call["clip"], Upload) and call["clip"].data == b"five seconds of film"
    # An ending has one clip. Another, were there one, is a message of its own.
    assert chat.show("video", CLIP)
    assert len(chat.media()) == 2


def test_the_clip_goes_into_the_first_picture_after_the_ending_and_no_later_one() -> None:
    chat = Chat()
    chat.tell(ENDING)
    chat.show("photo", PICTURE)
    chat.show("photo", "https://v3b.fal.media/files/keepsake.jpg")  # something else, later
    assert chat.show("video", CLIP) == ""
    assert chat.media() == [
        f"live_photo:{PICTURE}+upload:ending.mp4",
        "photo:https://v3b.fal.media/files/keepsake.jpg",
    ]


def test_it_is_not_done_until_the_game_is_told_to() -> None:
    chat = Chat(live=False)
    chat.tell(ENDING)
    chat.show("photo", PICTURE)
    assert chat.show("video", CLIP)
    assert chat.media() == [f"photo:{PICTURE}", f"video:{CLIP}"] and chat.fetched == []


def test_only_an_endings_own_picture_and_clip_are_joined() -> None:
    chat = Chat()
    # A scene's picture and a clip that follows it are a chapter's, and stay two messages.
    chat.tell(SCENE)
    chat.show("photo", PICTURE)
    assert chat.show("video", CLIP) and len(chat.media()) == 2
    # After an ending: a hero's face is not the ending's picture, nor a clip with words
    # under it the ending's clip; and a file already on this machine is not an address.
    chat.tell(ENDING)
    chat.show("photo", "https://v3b.fal.media/files/face.jpg", "Your hero")
    assert chat.show("video", CLIP) and len(chat.media()) == 4  # no picture of the ending yet
    chat.show("photo", PICTURE)
    assert chat.show("video", CLIP, "The chapter you closed")
    assert chat.show("video", Upload("long.mp4", b"twenty-two seconds", "video/mp4"))
    assert not any(m.startswith("live_photo") for m in chat.media())
    # A story begun again leaves the old ending's picture alone.
    chat.tell(SCENE)
    assert chat.show("video", CLIP) and not any(m.startswith("live_photo") for m in chat.media())


@pytest.mark.parametrize("trouble", ["older", "no file", "refused", "no way to fetch"])
def test_a_clip_that_cannot_be_put_there_arrives_as_it_always_did(trouble: str) -> None:
    chat = Chat()
    chat.tell(ENDING)
    chat.show("photo", PICTURE)
    if trouble == "older":
        chat.tg.knows_live_photos = False
    elif trouble == "no file":
        chat.deliverer.fetch = lambda address: None
    elif trouble == "refused":
        chat.tg.fail_next("editMessageMedia", "server")
    else:
        chat.deliverer.fetch = None
    assert chat.show("video", CLIP)
    assert chat.media() == [f"photo:{PICTURE}", f"video:{CLIP}"]
    if trouble in ("no file", "no way to fetch"):
        # With nothing to hand over, Telegram is not asked at all.
        assert all(method != "editMessageMedia" for method, _ in chat.tg.calls)


def test_a_clip_is_fetched_only_from_where_it_was_made_and_only_if_small_enough() -> None:
    asked: list[tuple[str, int]] = []

    class Studio:
        class config:  # noqa: N801
            @staticmethod
            def from_vendor(address: str) -> bool:
                return address.startswith("https://v3b.fal.media/")

        @staticmethod
        def fetch(address: str, *, max_bytes: int, timeout: float) -> tuple[bytes, str]:
            asked.append((address, max_bytes))
            if "gone" in address:
                raise OSError("the vendor has deleted it")
            return bytearray(b"film"), "video/mp4"  # type: ignore[return-value]

    assert vendor_file(Studio, CLIP) == b"film"
    assert asked == [(CLIP, LIVE_MAX_BYTES)] and LIVE_MAX_BYTES == 10 * 1024 * 1024
    assert vendor_file(Studio, "https://example.org/somebody-elses.mp4") is None
    assert len(asked) == 1  # nothing is fetched from anywhere else, whatever an answer says
    assert vendor_file(Studio, "https://v3b.fal.media/files/gone.mp4") is None


def test_the_running_game_fetches_a_clip_through_its_studio(services: Services) -> None:
    bench = make_bench(services, allow=[ALICE])

    class Studio:
        shows: dict[str, Any] = {}

        class config:  # noqa: N801
            @staticmethod
            def from_vendor(address: str) -> bool:
                return True

        @staticmethod
        def fetch(address: str, *, max_bytes: int, timeout: float) -> tuple[bytes, str]:
            return b"film from " + address.encode(), "video/mp4"

    bench.engine.studio = Studio()  # type: ignore[assignment]
    deliverer = bench.frontend.deliverer
    assert deliverer.fetch is None  # a game that makes no clips has none to fetch
    TelegramFrontend(services, bench.engine, Bot(bench.tg), deliverer)
    assert deliverer.fetch is not None and deliverer.fetch(CLIP) == b"film from " + CLIP.encode()


def test_the_setting_and_what_the_stand_in_takes() -> None:
    owned = {"access": {"owner_telegram_id": ALICE}}
    assert not build_config(owned).tries("live_endings", ALICE)
    assert build_config({**owned, "telegram": {"live_endings": "maker"}}).tries(
        "live_endings", ALICE
    )
    with pytest.raises(ConfigError, match="telegram.live_endings must be off, maker or all"):
        build_config({"telegram": {"live_endings": "on"}})

    tg = FakeTelegram(FakeClock())
    tg.add_user(ALICE, "Alice")
    sent = tg.call("sendPhoto", {"chat_id": ALICE, "photo": PICTURE})
    photo, place = sent["photo"][-1]["file_id"], sent["message_id"]
    film = Upload("ending.mp4", b"film", "video/mp4")

    def edit(**changed: Any) -> Any:
        media = {"type": "live_photo", "media": "attach://clip", "photo": photo}
        args: dict[str, Any] = {"chat_id": ALICE, "message_id": place, "media": media, "clip": film}
        for key, value in changed.items():
            if key in media:
                media[key] = value
            else:
                args[key] = value
        return tg.call("editMessageMedia", args)

    plain = tg.call("sendMessage", {"chat_id": ALICE, "text": "words"})["message_id"]
    for bad in (
        {"message_id": plain},  # not a picture
        {"photo": "file-never-given-out"},
        {"type": "photo"},
        {"clip": None},
        {"clip": Upload("long.mp4", b"x" * (10 * 1024 * 1024 + 1), "video/mp4")},
    ):
        with pytest.raises(TelegramError):
            edit(**bad)
    assert edit()["message_id"] == place
