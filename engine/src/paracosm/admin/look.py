"""``paracosm look``: the bot's own face in Telegram, set by one command.

A bot in a chat list is a picture, a line on its profile, and a few sentences a newcomer
reads before pressing Start. All three used to be set by hand in @BotFather, with words
copied out of the runbook. The bot may set them for itself: its picture is the mark, which
the game carries as a file, and its words are the game's own (``about.bot_description``
and ``about.bot_short`` in strings/en.toml).

They are public words, so nothing is set until the maker has been shown them and said
yes. Run again after the words change, and they are set again.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from paracosm.paths import ENGINE_ROOT
from paracosm.strings import Catalogue
from paracosm.telegram.client import TelegramError, Upload

PICTURE = ENGINE_ROOT / "assets" / "bot.jpg"
# Telegram's own limits on the two texts.
MAX_DESCRIPTION = 512
MAX_SHORT = 120


class Asks(Protocol):
    def say(self, text: str = "") -> None: ...
    def ask(self, prompt: str) -> str: ...


Call = Callable[..., Any]


def _now(call: Call, method: str, field: str) -> str:
    """What the bot says of itself today, or nothing if Telegram will not say."""
    try:
        return str((call(method, {}) or {}).get(field) or "")
    except (TelegramError, OSError):
        return ""


def _why(error: Exception) -> str:
    if isinstance(error, TelegramError):
        return f"Telegram said: {error.description or error.code}"
    return "Telegram could not be reached"


def set_look(call: Call, strings: Catalogue, person: Asks, *, yes: bool = False) -> int:
    """Show the bot's picture and words, ask once, and set them. Returns 0 when all
    three are set, 1 when any was not, 2 when nothing could be tried."""
    description = strings.t("about.bot_description")
    short = strings.t("about.bot_short")
    if len(description) > MAX_DESCRIPTION or len(short) > MAX_SHORT:
        person.say("The bot's words are longer than Telegram takes. Nothing was changed.")
        return 2
    if not PICTURE.is_file():
        person.say(f"The bot's picture is missing from the game ({PICTURE}). Nothing was changed.")
        return 2
    try:
        me = dict(call("getMe", {}) or {})
    except (TelegramError, OSError) as error:
        person.say(f"The bot could not be asked who it is. {_why(error)}. Nothing was changed.")
        return 2
    name = "@" + str(me.get("username") or "your bot")
    was_description = _now(call, "getMyDescription", "description")
    was_short = _now(call, "getMyShortDescription", "short_description")

    person.say(f"This gives {name} its face in Telegram. Three things:")
    person.say()
    person.say("1. Its picture: the mark, three arches of light on ink.")
    person.say(f"   ({PICTURE})")
    person.say()
    person.say("2. What a newcomer reads before pressing Start:")
    for line in description.split("\n"):
        person.say(f"   {line}")
    if was_description and was_description != description:
        person.say("   It says this now:")
        for line in was_description.split("\n"):
            person.say(f"     {line}")
    elif was_description == description:
        person.say("   (It says this already.)")
    person.say()
    person.say("3. The line on its profile:")
    person.say(f"   {short}")
    if was_short and was_short != short:
        person.say(f"   It says this now: {was_short}")
    elif was_short == short:
        person.say("   (It says this already.)")
    person.say()
    person.say("These are public: anyone who finds the bot reads them.")
    if not yes and person.ask("Set all three? [y/N] ").strip().lower() not in ("y", "yes"):
        person.say("Nothing was changed.")
        return 0

    failed = 0
    steps: list[tuple[str, str, dict[str, Any]]] = [
        ("Its picture", "setMyProfilePhoto", {
            # A picture is sent as a file beside the call, and named in it.
            "photo": {"type": "static", "photo": "attach://picture"},
            "picture": Upload("bot.jpg", PICTURE.read_bytes(), "image/jpeg"),
        }),
        ("What a newcomer reads", "setMyDescription", {"description": description}),
        ("The line on its profile", "setMyShortDescription", {"short_description": short}),
    ]  # fmt: skip
    for what, method, params in steps:
        try:
            call(method, params)
        except (TelegramError, OSError) as error:
            failed += 1
            person.say(f"  ✗ {what}: not set. {_why(error)}.")
            if method == "setMyProfilePhoto":
                person.say(f"    It can be set by hand: send {PICTURE} to @BotFather "
                           "(/mybots, the bot, Edit Bot, Edit Botpic).")  # fmt: skip
        else:
            person.say(f"  ✓ {what}: set.")
    if failed:
        person.say("Not all of it was set. Running this again tries what is left; setting "
                   "one twice does no harm.")  # fmt: skip
        return 1
    person.say(f"Done. Open {name} in Telegram to see it; the picture can take a minute.")
    return 0
