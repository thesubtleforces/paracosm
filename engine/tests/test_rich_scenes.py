"""A scene as one message under its picture: Telegram's rich messages, tried by the maker
before any player is sent one, and never at the cost of a scene arriving."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, choices, make_bench
from paracosm.admin import cli
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config
from paracosm.core.actions import Action, Choice, Reply
from paracosm.strings import Catalogue
from paracosm.telegram.client import Bot, TelegramError, Upload
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.fake import FakeMessage, FakeTelegram
from paracosm.telegram.frontend import TelegramFrontend
from paracosm.telegram.render import PICTURE_BLOCK, render_rich, render_text
from paracosm.telegram.sender import PacedSender
from test_party import GROUP, begin, seat_users, table_library

ALICE = 111
SCENE = Reply(
    kind="scene",
    text="Wind leans on the glass, and 2 < 3.\n\nBelow, Orla Finch stops on the stair.",
    dice_line="🎲 Read the brass: needed 9, rolled 16. It works.",
    status_line="Chapter 1 of 3 · 1 of 3 steps",
    choices=(Choice(key="1", label="Go up"), Choice(key="2", label="Wait")),
    hint="Tap a choice, or say it your own way.",
    extra={
        "choice_seq": 3,
        "place": "The lamp room",
        "goal_line": "Find out why the light went dark",
        "risk_line": "If it goes wrong: choice 1 gets you hurt",
        "met": [{"name": "Orla Finch", "who": "the relief keeper"}],
    },
)


def words(markup: str) -> list[str]:
    """What a reader reads, whatever it is set in."""
    return re.sub(r"<[^>]+>", " ", markup).split()


# -- how a scene is set ------------------------------------------------------------------------


def test_a_rich_scene_says_what_the_plain_one_says_and_sets_it_as_a_page() -> None:
    rich, plain = render_rich(SCENE), render_text(SCENE)
    assert sorted(words(rich)) == sorted(words(plain))  # not a word more, not a word fewer
    assert "<h3>📍 The lamp room</h3>" in rich
    # The telling in paragraphs, a newcomer's name in bold, and nothing a player or a
    # model wrote left as markup.
    assert "<p>Wind leans on the glass, and 2 &lt; 3.</p>" in rich
    assert "<p>Below, <b>Orla Finch</b> stops on the stair.</p>" in rich
    assert "<blockquote>" not in rich
    # The choices written out, what they risk under them, and where the story stands last
    # of all, as the message's footer.
    assert "<p><b>1" in rich and "</p><p>If it goes wrong: choice 1 gets you hurt</p>" in rich
    assert rich.endswith("<footer>Chapter 1 of 3 · 1 of 3 steps</footer>")
    opening = replace(SCENE, extra={**SCENE.extra, "title": "The Drowned Light",
                                    "premise": "You keep a light that has gone dark."})  # fmt: skip
    assert render_rich(opening).index("<h2>The Drowned Light</h2>") < render_rich(opening).index(
        "<h3>📍"
    )
    ending = Reply(kind="ending", text="The lamp turns again.", extra={
        "mark": "The end: The Light Kept", "yours": "One of three endings.", "stats": "17 turns",
    })  # fmt: skip
    told = render_rich(ending)
    assert sorted(words(told)) == sorted(words(render_text(ending)))
    assert "<p><b>The end: The Light Kept</b><br>One of three endings.</p>" in told
    assert "<footer>" not in told


# -- in play -----------------------------------------------------------------------------------


def rich_bench(services: Services) -> Bench:
    bench = make_bench(services, allow=[ALICE, GROUP])
    bench.tg.add_user(ALICE, "Alice")
    bench.frontend.deliverer.wants = lambda kind, chat_id: kind == "rich_scenes"
    return bench


def rich_scenes(bench: Bench, chat: int = ALICE) -> list[FakeMessage]:
    return [m for m in bench.tg.bot_messages(chat) if m.rich]


def play_two(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)  # the first story on the shelf: its opening scene
    bench.tap(ALICE, ALICE, 0)  # a first move: its second scene


def test_a_scene_in_a_chat_of_one_is_a_rich_message_put_where_the_plain_one_was(
    services: Services,
) -> None:
    bench = rich_bench(services)
    play_two(bench)
    first, second = rich_scenes(bench)
    assert bench.scenes(ALICE) == []  # no scene is set the old way beside them
    assert "<h3>📍" in second.text and "<footer>Chapter 1 of 3" in second.text
    assert any("callback_data" in b for b in second.buttons())
    # Put by editing the line that waited there: the one message, and safe to put again.
    assert bench.services.strings.t("system.working") in second.history
    # What it left behind is as it would have been: the old scene keeps the choice taken.
    assert [b for b in first.buttons() if "callback_data" in b] == []
    assert any("disabled" in b for b in first.buttons())


def test_nothing_is_set_as_a_rich_message_until_the_game_is_told_to(services: Services) -> None:
    bench = rich_bench(services)
    bench.frontend.deliverer.wants = lambda kind, chat_id: False
    play_two(bench)
    assert rich_scenes(bench) == [] and len(bench.scenes(ALICE)) == 2
    assert all("rich_message" not in args for _, args in bench.tg.calls)


@pytest.mark.parametrize("flag", ["knows_rich", "rich_from_plain"])
def test_a_scene_telegram_will_not_set_that_way_arrives_as_it_always_did(
    services: Services, flag: str
) -> None:
    bench = rich_bench(services)
    setattr(bench.tg, flag, False)
    play_two(bench)
    assert rich_scenes(bench) == []
    assert len(bench.scenes(ALICE)) == 2  # each scene once, in the old setting
    assert any("callback_data" in b for b in bench.scenes(ALICE)[-1].buttons())


def test_a_table_keeps_its_scenes_as_they_are(services: Services) -> None:
    bench = make_bench(services, allow=[GROUP], worlds=table_library())
    seat_users(bench)
    bench.frontend.deliverer.wants = lambda kind, chat_id: True
    begin(bench, 222)
    assert rich_scenes(bench, GROUP) == [] and len(bench.scenes(GROUP)) == 1


# -- the picture goes into the scene's own message ---------------------------------------------


def a_scene_standing(tg: FakeTelegram, clock: FakeClock) -> tuple[TelegramDeliverer, int]:
    tg.add_user(ALICE, "Alice")
    deliverer = TelegramDeliverer(PacedSender(tg, clock), Catalogue())
    deliverer.wants = lambda kind, chat_id: True
    place = Bot(tg).send_message(ALICE, "…")["message_id"]
    action = Action(id="a1", platform="telegram", player_id="pl_1", table_id="tb_1",
                    kind="typed", origin={"chat_id": ALICE})  # fmt: skip
    deliverer.finish(action, 1, {"chat_id": ALICE, "message_id": place}, SCENE)
    return deliverer, place


def test_a_scenes_picture_is_put_into_the_scene_over_its_words(tmp_path: Path) -> None:
    clock = FakeClock()
    tg = FakeTelegram(clock)
    deliverer, place = a_scene_standing(tg, clock)
    scene = tg.chats[ALICE].messages[place]
    buttons = scene.buttons()
    assert scene.rich and not scene.pictured

    assert deliverer.show(str(ALICE), "photo", "https://v3b.fal.media/files/x.jpg") == ""
    assert scene.pictured and scene.text == PICTURE_BLOCK + render_rich(SCENE)
    assert scene.buttons() == buttons  # an edit hands the buttons over again, or loses them
    assert [m for m in tg.bot_messages(ALICE) if m.media] == []  # no message of its own
    call = [args for method, args in tg.calls if method == "editMessageText"][-1]
    assert call["rich_message"]["media"] == [
        {"id": "scene", "media": {"type": "photo", "media": "https://v3b.fal.media/files/x.jpg"}}
    ]

    # A scene has one picture. Whatever is drawn after it is a message of its own.
    assert deliverer.show(str(ALICE), "photo", "https://v3b.fal.media/files/y.jpg")
    assert len([m for m in tg.bot_messages(ALICE) if m.media]) == 1
    # A scene delivered a second time is left as it stands, picture and all.
    again = Action(id="a1", platform="telegram", player_id="pl_1", table_id="tb_1",
                   kind="typed", origin={"chat_id": ALICE})  # fmt: skip
    deliverer.finish(again, 1, {"chat_id": ALICE, "message_id": place}, SCENE)
    assert scene.pictured


def test_a_picture_kept_on_this_machine_is_handed_over_as_a_file(tmp_path: Path) -> None:
    clock = FakeClock()
    tg = FakeTelegram(clock)
    deliverer, place = a_scene_standing(tg, clock)
    kept = tmp_path / "opening.jpg"
    kept.write_bytes(b"\xff\xd8 a picture")
    assert deliverer.show(str(ALICE), "photo", kept) == ""
    call = [args for method, args in tg.calls if method == "editMessageText"][-1]
    assert call["rich_message"]["media"][0]["media"]["media"] == "attach://scene"
    assert isinstance(call["scene"], Upload) and call["scene"].data == kept.read_bytes()
    assert tg.chats[ALICE].messages[place].pictured


def test_what_is_not_a_scenes_own_picture_is_a_message_of_its_own() -> None:
    clock = FakeClock()
    tg = FakeTelegram(clock)
    deliverer, place = a_scene_standing(tg, clock)
    scene = tg.chats[ALICE].messages[place]
    # A hero's face comes with words under it, and a clip is not a picture.
    assert deliverer.show(str(ALICE), "photo", "https://v3b.fal.media/f.jpg", "Your hero")
    assert deliverer.show(str(ALICE), "video", "https://v3b.fal.media/c.mp4")
    assert not scene.pictured and len([m for m in tg.bot_messages(ALICE) if m.media]) == 2
    # A picture Telegram will not put into the scene follows it, as pictures always did.
    tg.fail_next("editMessageText", "server")
    assert deliverer.show(str(ALICE), "photo", "https://v3b.fal.media/files/x.jpg")
    assert not scene.pictured and len([m for m in tg.bot_messages(ALICE) if m.media]) == 3
    # And where no scene stands as a rich message, there is nothing to put it into.
    plain = TelegramDeliverer(PacedSender(tg, clock), Catalogue())
    assert plain.show(str(ALICE), "photo", "https://v3b.fal.media/files/z.jpg")
    assert len([m for m in tg.bot_messages(ALICE) if m.media]) == 4


def test_the_running_game_sends_a_scenes_picture_that_way(services: Services) -> None:
    """The studio hands what it has made to the platform's own way of showing it."""
    bench = rich_bench(services)
    play_two(bench)

    class Studio:
        shows: dict[str, Any] = {}

    bench.engine.studio = Studio()  # type: ignore[assignment]
    TelegramFrontend(services, bench.engine, Bot(bench.tg), bench.frontend.deliverer)
    show = Studio.shows["telegram"]
    assert show(str(ALICE), "photo", "https://v3b.fal.media/files/x.jpg", "") == ""
    assert rich_scenes(bench)[-1].pictured


def test_the_stand_in_holds_a_rich_message_to_what_telegram_takes() -> None:
    tg = FakeTelegram(FakeClock())
    tg.add_user(ALICE, "Alice")

    def send(rich: dict[str, Any], **more: Any) -> Any:
        return tg.call("sendRichMessage", {"chat_id": ALICE, "rich_message": rich, **more})

    picture = [{"id": "scene", "media": {"type": "photo", "media": "attach://scene"}}]
    file = Upload("scene.jpg", b"a picture", "image/jpeg")
    assert send({"html": PICTURE_BLOCK + "<p>x</p>", "media": picture}, scene=file)
    for rich, more in (
        ({"html": PICTURE_BLOCK + "<p>x</p>"}, {}),  # a picture named and not handed over
        ({"html": "<p>x</p>", "media": picture}, {"scene": file}),  # one handed over, unnamed
        ({"html": PICTURE_BLOCK + "<p>x</p>", "media": picture}, {}),  # the file is not there
        ({"html": "<p>never closed"}, {}),
        ({"html": "<script>x</script>"}, {}),
        ({"html": "  "}, {}),
        ({"html": "<p>" + "x" * 33_000 + "</p>"}, {}),
    ):
        with pytest.raises(TelegramError):
            send(rich, **more)


# -- the setting, and the maker's sample -----------------------------------------------------------


def test_rich_scenes_are_off_until_asked_for_in_the_maker_s_chat_or_everyones() -> None:
    owned = {"access": {"owner_telegram_id": ALICE}}
    assert not build_config(owned).tries("rich_scenes", ALICE)
    maker = build_config({**owned, "telegram": {"rich_scenes": "maker"}})
    assert maker.tries("rich_scenes", ALICE) and not maker.tries("rich_scenes", 222)
    with pytest.raises(ConfigError, match="telegram.rich_scenes must be off, maker or all"):
        build_config({"telegram": {"rich_scenes": True}})


def test_one_command_tells_the_maker_what_their_telegram_will_take(
    services: Services, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeTelegram(FakeClock())
    fake.add_user(ALICE, "Alice")

    class Telegram:
        def __init__(self, token: str, base: str = "") -> None:
            self.fake = fake

        def call(self, method: str, params: Any = None, *, timeout: float = 15.0) -> Any:
            return self.fake.call(method, params)

    monkeypatch.setattr(cli, "BotAPI", Telegram)
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", "123:the-bots-own")
    asked = cli.build_parser().parse_args(["try", "scene"])
    owned = replace(services, config=replace(services.config, owner_telegram_id=ALICE))

    assert cli.cmd_try(asked, owned) == 0
    said = capsys.readouterr().out
    assert "1. A scene sent as one rich message: yes" in said
    assert "2. A scene put in place of a waiting line, as the game does it: yes" in said
    assert "3. Its picture put into the same message, over its words: yes" in said
    assert "paracosm set telegram.rich_scenes maker" in said and "Nothing is changed" in said
    whole, put = (m for m in fake.bot_messages(ALICE) if m.rich)
    assert not whole.pictured and put.pictured
    assert "Orla Finch" in put.text and "<footer>" in put.text
    # It is what a player would be sent: the choices written out, over one row of buttons.
    for sent in (whole, put):
        assert choices(sent) == [
            "1 🔎 Count the tally against the log · 75%",
            "2 🗣 Ask Orla what the strokes are · 60%",
        ]
        rows = (sent.reply_markup or {})["inline_keyboard"]
        assert [[found["text"] for found in row] for row in rows] == [["1 🔎", "2 🗣"]]

    fake.rich_from_plain = False  # the thing Telegram's pages do not settle
    assert cli.cmd_try(asked, owned) == 1
    said = capsys.readouterr().out
    assert "1. A scene sent as one rich message: yes" in said
    assert (
        "2. A scene put in place of a waiting line, as the game does it: NO. Telegram said: "
        in said
    )
    assert "3." not in said and "Paste these lines back" in said
    assert "paracosm set telegram.rich_scenes" not in said
