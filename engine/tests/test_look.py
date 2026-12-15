"""``paracosm look``: the bot's own picture and words, set by one command.

The words are public, so nothing is set until the maker has been shown them and has said
yes. What is set is the game's own: the mark it carries as a file, and two lines of its
catalogue. Telegram is stood in for.
"""

from __future__ import annotations

import argparse
from typing import Any

import pytest

from paracosm.admin import cli
from paracosm.admin.look import MAX_DESCRIPTION, MAX_SHORT, PICTURE, set_look
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.strings import Catalogue
from paracosm.telegram.client import TelegramError, Upload
from paracosm.telegram.fake import FakeTelegram


class Person:
    """The maker at the terminal: what they were told, and what they answer."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.said: list[str] = []
        self.asked: list[str] = []

    def say(self, text: str = "") -> None:
        self.said.append(text)

    def ask(self, prompt: str) -> str:
        self.asked.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    @property
    def told(self) -> str:
        return "\n".join(self.said)


@pytest.fixture
def tg() -> FakeTelegram:
    return FakeTelegram(FakeClock())


def words() -> tuple[str, str]:
    strings = Catalogue()
    return strings.t("about.bot_description"), strings.t("about.bot_short")


def test_the_game_carries_its_own_picture_and_it_is_one_telegram_takes() -> None:
    data = PICTURE.read_bytes()
    assert data.startswith(b"\xff\xd8\xff")  # a JPEG: the one kind a bot's picture may be
    assert 2_000 < len(data) < 200_000
    description, short = words()
    assert 0 < len(description) <= MAX_DESCRIPTION == 512 and 0 < len(short) <= MAX_SHORT == 120


def test_the_maker_is_shown_all_three_and_nothing_is_set_until_they_say_yes(
    tg: FakeTelegram,
) -> None:
    description, short = words()
    person = Person("n")
    assert set_look(tg.call, Catalogue(), person) == 0
    # Shown: the picture, every line of what a newcomer reads, and the profile line.
    assert str(PICTURE) in person.told and short in person.told
    assert all(line in person.told for line in description.split("\n") if line)
    assert "These are public" in person.told and person.asked == ["Set all three? [y/N] "]
    assert "Nothing was changed." in person.told
    assert (tg.profile_photo, tg.description, tg.short_description) == (b"", "", "")
    # Anything but a yes is a no.
    for answer in ("", "maybe", "no"):
        assert set_look(tg.call, Catalogue(), Person(answer)) == 0
        assert (tg.profile_photo, tg.description, tg.short_description) == (b"", "", "")


def test_a_yes_sets_the_picture_and_both_texts_from_the_games_own_words(tg: FakeTelegram) -> None:
    description, short = words()
    person = Person("y")
    assert set_look(tg.call, Catalogue(), person) == 0
    assert tg.profile_photo == PICTURE.read_bytes()
    assert (tg.description, tg.short_description) == (description, short)
    assert person.told.count("✓") == 3 and "✗" not in person.told
    assert "Done. Open @" in person.told
    # Run again, it says the words are there already, and asks all the same.
    again = Person("yes")
    assert set_look(tg.call, Catalogue(), again) == 0
    assert again.told.count("(It says this already.)") == 2 and again.asked


def test_what_the_bot_says_now_is_shown_beside_what_it_would_say(tg: FakeTelegram) -> None:
    tg.description, tg.short_description = "An old line about dice.", "Old profile line."
    person = Person("n")
    set_look(tg.call, Catalogue(), person)
    assert "It says this now:" in person.told and "An old line about dice." in person.told
    assert "It says this now: Old profile line." in person.told
    assert tg.description == "An old line about dice."  # and it still does


def test_asked_not_to_ask_it_sets_them_without_a_question(tg: FakeTelegram) -> None:
    person = Person()
    assert set_look(tg.call, Catalogue(), person, yes=True) == 0
    assert person.asked == [] and tg.description and tg.profile_photo


def test_a_telegram_that_will_not_take_the_picture_still_gets_the_words(tg: FakeTelegram) -> None:
    """A Bot API server from before a bot could set its own picture answers that there is
    no such method. The words are still set, and the maker is told how to set the picture
    by hand."""
    real = tg.call

    def older(method: str, params: Any = None, **more: Any) -> Any:
        if method == "setMyProfilePhoto":
            raise TelegramError(method, 404, "Not Found: method not found")
        return real(method, params, **more)

    description, short = words()
    person = Person("y")
    assert set_look(older, Catalogue(), person) == 1
    assert (tg.description, tg.short_description) == (
        description,
        short,
    ) and tg.profile_photo == b""
    assert "✗ Its picture: not set. Telegram said: Not Found: method not found." in person.told
    assert "@BotFather" in person.told and str(PICTURE) in person.told
    assert "Not all of it was set." in person.told


def test_with_telegram_away_nothing_is_asked_and_nothing_is_changed() -> None:
    def away(method: str, params: Any = None, **more: Any) -> Any:
        raise OSError("no route")

    person = Person("y")
    assert set_look(away, Catalogue(), person) == 2
    assert person.asked == [] and "could not be asked who it is" in person.told


def test_the_stand_in_telegram_refuses_what_the_real_one_refuses(tg: FakeTelegram) -> None:
    picture = Upload("bot.jpg", PICTURE.read_bytes(), "image/jpeg")
    # A picture that is not a JPEG, one named but not sent, and one sent by an old id.
    for params in (
        {
            "photo": {"type": "static", "photo": "attach://p"},
            "p": Upload("x.png", b"\x89PNG", "image/png"),
        },
        {"photo": {"type": "static", "photo": "attach://missing"}, "p": picture},
        {"photo": {"type": "static", "photo": "AgACAgQAAxkBAAI"}},
        {"photo": {"type": "sticker", "photo": "attach://p"}, "p": picture},
    ):
        with pytest.raises(TelegramError):
            tg.call("setMyProfilePhoto", params)
    with pytest.raises(TelegramError):
        tg.call("setMyDescription", {"description": "x" * 513})
    with pytest.raises(TelegramError):
        tg.call("setMyShortDescription", {"short_description": "x" * 121})
    assert tg.call(
        "setMyProfilePhoto", {"photo": {"type": "static", "photo": "attach://p"}, "p": picture}
    )
    assert tg.call("getMyDescription", {}) == {"description": ""}


def test_the_command_needs_a_bot_and_talks_to_the_bots_own_token(
    services: Services, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from paracosm.admin import setup

    asked = argparse.Namespace(yes=True)
    monkeypatch.delenv("PARACOSM_BOT_TOKEN", raising=False)
    assert cli.cmd_look(asked, services) == 2
    assert "token is not set" in capsys.readouterr().err

    made: list[FakeTelegram] = []

    class Telegram:
        def __init__(self, token: str, base: str = "") -> None:
            assert token == "123:the-bots-own"
            self.fake = FakeTelegram(FakeClock())
            made.append(self.fake)

        def call(self, method: str, params: Any = None, *, timeout: float = 15.0) -> Any:
            return self.fake.call(method, params)

    monkeypatch.setattr(cli, "BotAPI", Telegram)
    monkeypatch.setattr(setup, "Console", lambda: Person())
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", "123:the-bots-own")
    assert cli.cmd_look(asked, services) == 0
    assert made and made[0].description and made[0].profile_photo == PICTURE.read_bytes()
