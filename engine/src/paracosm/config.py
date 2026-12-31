"""Configuration.

Everything that can be tuned without a code change lives in TOML. Secrets never do: the
bot token and API keys come from the environment only.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

# The pre-launch seed, line by line (USD), plus the standing free-play line.
DEFAULT_BUDGETS: dict[str, float] = {
    "bakeoff": 8.0,
    "prompt_tuning": 15.0,
    "media_tests": 12.0,
    "starter_content": 8.0,
    "pilot": 25.0,
    "payment_tests": 10.0,
    "nightly": 6.0,
    "reserve": 16.0,
    "free_play": 50.0,
    # Money the owner added for one piece of work, on top of the seed. 31 December 2026:
    # $10 to check a new everyday narrator and, with it, a wider field of models.
    "ad_hoc": 10.0,
}

# Lines that make up the one-time $100 seed. free_play is a standing monthly line.
SEED_LINES: tuple[str, ...] = (
    "bakeoff",
    "prompt_tuning",
    "media_tests",
    "starter_content",
    "pilot",
    "payment_tests",
    "nightly",
    "reserve",
)

# One-time lines that are not part of the seed: what the owner added on top of it.
ADDED_LINES: tuple[str, ...] = ("ad_hoc",)
# Every line that is counted once and for all, and not over a rolling month.
ONE_TIME_LINES: tuple[str, ...] = SEED_LINES + ADDED_LINES

ACCESS_MODES = ("allowlist", "open")
# Who is shown the face of someone their story has introduced (``media/faces.py``).
PEOPLE_FACES = ("everyone", "plans", "off")
# Where a story offers its player a scene to step into: once it has ended (its last place,
# to walk around in) or at its last decision (the moment itself, where a tapped act is the
# player's answer).
SCENES_AT = ("ending", "decision")
# What keeps a directed scene's moment waiting for its player's tap: its own words ("stays
# in place, waiting"), or the model's own pause, which the scene's page asks for once the
# opening shot is on the screen, and ends at the tap.
SCENES_HOLD = ("words", "pause")
# The most scenes to step into a month that the pilot's plan may give each player. A scene
# costs the maker about three dollars, so the number is the maker's to set, and it has a ceiling.
MAX_PILOT_WALKS = 30


@dataclass(frozen=True)
class Config:
    env: str = "dev"
    home: Path = Path("data")
    access_mode: str = "allowlist"
    # While the doors are closed: scenes to step into, a month, for each player let in.
    pilot_walks: int = 0
    owner_telegram_id: int | None = None
    maintenance: bool = False
    offers_enabled: bool = False
    payments_enabled: bool = False
    telegram_api_base: str = "https://api.telegram.org"
    long_poll_seconds: int = 25
    turn_budget_seconds: float = 20.0
    # Tables handled at the same time. Each one holds a model call while it waits, so this
    # is how many players can be mid-turn at once. Measured with the drill: with 200 chats
    # all moving in the same instant, 8 workers answer half within 30 seconds, 48 within 3.
    workers: int = 32
    # Which version of the terms a player accepts when they begin a story. Change it when
    # the terms change, and every player is asked again the next time they start one.
    terms_version: str = "draft-1"
    # The faces of the people a story's hero meets. "everyone": drawn on this machine when
    # its plans are written, and shown to whoever plays. "plans": drawn as each person is
    # met, for players whose plan keeps characters recognisable. "off": none.
    people_faces: str = "everyone"
    scenes_at: str = "ending"
    scenes_hold: str = "words"
    # A place the vendor built for a scene is kept there. True: a later start of the same
    # scene opens it, and is spared the half minute of building. False: every start builds.
    scenes_keep_places: bool = True
    # The vendor keeps no recording of a scene at a decision. True: the player's own
    # browser records the seconds of their act, and the game sends the clip to their chat.
    scenes_keep_clips: bool = True
    # A story's map: its places as one picture, lit in the app as each is reached. Drawn
    # on this machine for the starter stories when their plans are written, and for a
    # story a player describes where their plan gives pictures. False: no map is drawn or
    # shown, and the app lists the places a story has been.
    maps_drawn: bool = True
    budgets: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_BUDGETS))
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def bot_token(self) -> str | None:
        return os.environ.get("PARACOSM_BOT_TOKEN") or None

    def tries(self, kind: str, chat_id: int) -> bool:
        """Whether a new kind of Telegram message goes to this chat: to every chat where
        its setting is "all", and to the maker's own chat alone where it is "maker"."""
        mode = str(self.section("telegram").get(kind, "off"))
        return mode == "all" or (mode == "maker" and chat_id == self.owner_telegram_id)

    def section(self, name: str) -> Mapping[str, Any]:
        value = self.raw.get(name, {})
        return value if isinstance(value, Mapping) else {}

    def with_home(self, home: Path) -> Config:
        return replace(self, home=home)


# New kinds of Telegram message, each tried in the maker's own chat before anyone else
# is sent one. What each is, is said beside its setting in config/paracosm.example.toml.
TRIED_KINDS = ("roll_drawn", "roll_bar", "rich_scenes", "live_endings")
TRY_MODES = ("off", "maker", "all")


class ConfigError(ValueError):
    pass


def _as_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ConfigError(f"{name} must be true or false")


def load_config(path: Path | None = None, *, home: Path | None = None) -> Config:
    """Load configuration from a TOML file. With no file, safe defaults apply."""
    raw: dict[str, Any] = {}
    if path is None:
        env_path = os.environ.get("PARACOSM_CONFIG")
        path = Path(env_path) if env_path else None
    if path is not None:
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
    return build_config(raw, home=home)


def build_config(raw: Mapping[str, Any], *, home: Path | None = None) -> Config:
    """The configuration that settings already read from a file amount to. It raises
    ``ConfigError`` for settings the game could not run with, and touches nothing."""
    access = raw.get("access", {})
    switches = raw.get("switches", {})
    telegram = raw.get("telegram", {})
    turn = raw.get("turn", {})

    access_mode = str(access.get("mode", "allowlist"))
    if access_mode not in ACCESS_MODES:
        raise ConfigError("access.mode must be " + " or ".join(ACCESS_MODES))

    owner = access.get("owner_telegram_id")
    owner_id = int(owner) if owner not in (None, 0, "") else None

    _as_bool(telegram.get("private_answers", True), "telegram.private_answers")
    for kind in TRIED_KINDS:
        if str(telegram.get(kind, "off")) not in TRY_MODES:
            raise ConfigError(
                f"telegram.{kind} must be " + ", ".join(TRY_MODES[:-1]) + f" or {TRY_MODES[-1]}"
            )

    pilot_walks = access.get("pilot_walks", 0)
    if (
        isinstance(pilot_walks, bool)
        or not isinstance(pilot_walks, int)
        or not 0 <= pilot_walks <= MAX_PILOT_WALKS
    ):
        raise ConfigError(
            f"access.pilot_walks must be a whole number from 0 to {MAX_PILOT_WALKS}: how many "
            "scenes a month each pilot player may step into"
        )

    budgets = dict(DEFAULT_BUDGETS)
    for name, amount in (raw.get("budgets") or {}).items():
        if not isinstance(amount, int | float) or amount < 0:
            raise ConfigError(f"budgets.{name} must be a non-negative number")
        budgets[str(name)] = float(amount)

    for name, offered in (raw.get("sell") or {}).items():
        if not isinstance(offered, bool):
            raise ConfigError(f"sell.{name} must be true or false")

    people_faces = (raw.get("faces") or {}).get("people", "everyone")
    if people_faces not in PEOPLE_FACES:
        raise ConfigError(
            'faces.people must be "everyone" (drawn on this machine, shown to whoever '
            'plays), "plans" (drawn as someone is met, on plans that keep characters '
            'recognisable) or "off"'
        )

    scenes_at = (raw.get("scenes") or {}).get("at", "ending")
    if scenes_at not in SCENES_AT:
        raise ConfigError(
            'scenes.at must be "ending" (a story\'s last place, to walk around in once it '
            'is over) or "decision" (its last moment, where the act you tap is your answer)'
        )

    scenes_hold = (raw.get("scenes") or {}).get("hold", "words")
    if scenes_hold not in SCENES_HOLD:
        raise ConfigError(
            'scenes.hold must be "words" (a moment waits because its words say so) or '
            '"pause" (the model itself is paused until an act is tapped)'
        )

    scenes_keep_places = _as_bool(
        (raw.get("scenes") or {}).get("keep_places", True), "scenes.keep_places"
    )

    scenes_keep_clips = _as_bool(
        (raw.get("scenes") or {}).get("keep_clips", True), "scenes.keep_clips"
    )

    maps_drawn = _as_bool((raw.get("maps") or {}).get("drawn", True), "maps.drawn")

    cfg_home = home or Path(os.environ.get("PARACOSM_HOME") or raw.get("home", "data"))

    return Config(
        env=str(raw.get("env", "dev")),
        home=Path(cfg_home),
        access_mode=access_mode,
        pilot_walks=pilot_walks,
        people_faces=people_faces,
        scenes_at=scenes_at,
        scenes_hold=scenes_hold,
        scenes_keep_places=scenes_keep_places,
        scenes_keep_clips=scenes_keep_clips,
        maps_drawn=maps_drawn,
        owner_telegram_id=owner_id,
        maintenance=_as_bool(switches.get("maintenance", False), "switches.maintenance"),
        offers_enabled=_as_bool(switches.get("offers_enabled", False), "switches.offers_enabled"),
        payments_enabled=_as_bool(
            switches.get("payments_enabled", False), "switches.payments_enabled"
        ),
        telegram_api_base=str(telegram.get("api_base", "https://api.telegram.org")).rstrip("/"),
        long_poll_seconds=int(telegram.get("long_poll_seconds", 25)),
        turn_budget_seconds=float(turn.get("budget_seconds", 20.0)),
        workers=int(raw.get("workers", 32)),
        terms_version=str((raw.get("legal") or {}).get("terms_version", "draft-1")),
        budgets=budgets,
        raw=raw,
    )
