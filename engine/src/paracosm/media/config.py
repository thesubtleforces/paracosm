"""What makes each kind of media, and what a piece costs: ``config/media.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from paracosm.paths import CONFIG_DIR

MEDIA_PATH = CONFIG_DIR / "media.toml"


@dataclass(frozen=True)
class Piece:
    """One kind of thing that can be made."""

    name: str
    endpoint: str
    usd: float = 0.0  # for one piece
    usd_per_1000_chars: float = 0.0  # for a voice, which is priced by length
    wait_seconds: float = 45.0
    options: dict[str, Any] = field(default_factory=dict)

    def cost(self, chars: int = 0) -> float:
        return round(self.usd + self.usd_per_1000_chars * chars / 1000.0, 6)

    def shape(self, frame: str = "") -> dict[str, Any]:
        """What the vendor is told of a picture's shape. A model that takes a shape and not
        a size is given its shape. Any other is given a size: the one the price list keeps
        for the frame the picture will stand in, where it keeps one, and else its usual."""
        options = self.options
        if options.get("aspect_ratio"):
            return {"aspect_ratio": str(options["aspect_ratio"])}
        framed = bool(frame) and f"{frame}_width" in options and f"{frame}_height" in options
        wide, high = (f"{frame}_width", f"{frame}_height") if framed else ("width", "height")
        return {
            "image_size": {
                "width": int(options.get(wide, 896)),
                "height": int(options.get(high, 672)),
            }
        }


@dataclass(frozen=True)
class WalkConfig:
    """A scene a player steps into: which model runs it, for how long, and what bounds it."""

    model: str = "reactor/happy-oyster-adventure"
    seconds: int = 60  # how long a scene plays
    attach_seconds: int = 150  # a scene started has this long to show its page a picture
    record_seconds: int = 30  # once its page shows it, the vendor's record has this long to
    grace_seconds: int = 20  # beyond both, the vendor ends it by itself
    build_seconds: int = 45  # what joining and building usually take: for estimates only
    places: int = 4  # scenes at once
    tries: int = 3  # times a scene that never played may be opened again
    misses_a_day: int = 3  # starts that come to nothing, per player: then none until tomorrow
    pass_seconds: int = 120  # how long a tap's pass is good for
    quiet_seconds: int = 20  # a page that says nothing for this long has gone
    usd_per_second: float = 0.0278  # booked when the vendor's own list cannot be read
    daily_usd: float = 30.0  # more than this on scenes in a day rests them until tomorrow
    keep_days: int = 7  # a scene made ready and never opened is let go after this long

    @property
    def longest(self) -> int:
        """The longest a scene can be held at the vendor, whatever else happens."""
        return self.attach_seconds + self.seconds + self.grace_seconds

    @property
    def kind(self) -> str:
        """Which kind of model runs scenes: "world" for one that builds a place once and
        lets it be travelled (HappyOyster), "keys" for one that keeps a picture moving by
        its words (LingBot). The two are told of a place differently, started differently
        and steered differently, and everything that differs asks this."""
        return "world" if "happy-oyster" in self.model else "keys"

    @property
    def usual(self) -> int:
        """About how long a scene that plays is held at the vendor, for saying what one
        costs. A world is built on the vendor's clock, after its page has joined."""
        return self.seconds + (self.build_seconds if self.kind == "world" else 15)


@dataclass(frozen=True)
class SteeredConfig:
    """The longer cutscene, made at the video vendor: which model, how long, how much."""

    model: str = "reactor/helios"
    steps: int = 12  # how long it runs: about twenty seconds
    turn_at: int = 4  # the step at which the second beat begins
    wait_seconds: int = 120  # how long the vendor is given before the short kind is made
    record_seconds: int = 40  # how long its recording is waited for after that
    fetch_seconds: int = 90  # and how long fetching its pieces may take in all
    usd_per_second: float = 0.0017  # booked when the vendor's own list cannot be read
    most_pieces: int = 24  # a recording in more pieces than this is not a clip
    piece_bytes: int = 4 * 1024 * 1024
    clip_bytes: int = 16 * 1024 * 1024


@dataclass(frozen=True)
class MediaConfig:
    images: dict[str, Piece]
    clips: dict[str, Piece]
    voices: dict[str, Piece]
    safety: bool = True
    expire_seconds: int = 86_400
    daily_usd: float = 5.0
    # Where a made file may be fetched from to be kept: the vendor's own file hosts.
    keep_from: tuple[str, ...] = ("fal.media",)
    walk: WalkConfig = field(default_factory=WalkConfig)
    steered: SteeredConfig = field(default_factory=SteeredConfig)

    def piece(self, name: str) -> Piece | None:
        return self.images.get(name) or self.clips.get(name) or self.voices.get(name)

    def from_vendor(self, url: str) -> bool:
        """Whether an address is one of the vendor's own file hosts, over https. Nothing
        is ever fetched from anywhere else, whatever an answer says."""
        try:
            parts = urlparse(url)
        except ValueError:
            return False
        host = (parts.hostname or "").lower()
        return parts.scheme == "https" and any(
            host == known or host.endswith("." + known) for known in self.keep_from
        )


def load_media(path: Path | None = None) -> MediaConfig:
    with open(path or MEDIA_PATH, "rb") as fh:
        raw = tomllib.load(fh)
    defaults = dict(raw.get("defaults") or {})
    wait = float(defaults.get("wait_seconds", 45))
    known = ("endpoint", "usd", "usd_per_1000_chars", "wait_seconds")

    def pieces(section: str) -> dict[str, Piece]:
        found: dict[str, Piece] = {}
        for name, body in (raw.get(section) or {}).items():
            found[name] = Piece(
                name=name,
                endpoint=str(body["endpoint"]),
                usd=float(body.get("usd", 0.0)),
                usd_per_1000_chars=float(body.get("usd_per_1000_chars", 0.0)),
                wait_seconds=float(body.get("wait_seconds", wait)),
                options={k: v for k, v in body.items() if k not in known},
            )
        return found

    return MediaConfig(
        images=pieces("images"),
        clips=pieces("clips"),
        voices=pieces("voices"),
        safety=bool(defaults.get("safety", True)),
        expire_seconds=int(defaults.get("expire_seconds", 86_400)),
        daily_usd=float(defaults.get("daily_usd", 5.0)),
        keep_from=tuple(str(host).lower() for host in defaults.get("keep_from", ["fal.media"])),
        walk=_walk(dict(raw.get("walk") or {})),
        steered=_steered(dict(raw.get("steered") or {})),
    )


def _steered(raw: dict[str, Any]) -> SteeredConfig:
    base = SteeredConfig()

    def whole(name: str, least: int, most: int) -> int:
        return max(least, min(most, int(raw.get(name, getattr(base, name)))))

    steps = whole("steps", 4, 30)
    return SteeredConfig(
        model=str(raw.get("model", base.model)),
        steps=steps,
        turn_at=min(whole("turn_at", 1, 29), steps - 1),
        wait_seconds=whole("wait_seconds", 30, 300),
        record_seconds=whole("record_seconds", 5, 120),
        fetch_seconds=whole("fetch_seconds", 10, 300),
        usd_per_second=max(0.0, float(raw.get("usd_per_second", base.usd_per_second))),
    )


def _walk(raw: dict[str, Any]) -> WalkConfig:
    """The scene's settings, each kept inside what the vendor and good sense allow."""
    base = WalkConfig()

    def whole(name: str, least: int, most: int) -> int:
        return max(least, min(most, int(raw.get(name, getattr(base, name)))))

    model = str(raw.get("model", base.model))
    world = "happy-oyster" in model
    return WalkConfig(
        model=model,
        # A world's maker lets one be travelled for two minutes at most.
        seconds=whole("seconds", 30, 120 if world else 180),
        attach_seconds=whole("attach_seconds", 15, 240),
        record_seconds=whole("record_seconds", 0, 60),
        grace_seconds=whole("grace_seconds", 10, 120),
        build_seconds=whole("build_seconds", 0, 180),
        places=whole("places", 1, 100),
        tries=whole("tries", 1, 5),
        misses_a_day=whole("misses_a_day", 1, 20),
        pass_seconds=whole("pass_seconds", 30, 600),
        quiet_seconds=whole("quiet_seconds", 10, 60),
        usd_per_second=max(0.0, float(raw.get("usd_per_second", base.usd_per_second))),
        daily_usd=max(0.0, float(raw.get("daily_usd", base.daily_usd))),
        keep_days=whole("keep_days", 1, 60),
    )
