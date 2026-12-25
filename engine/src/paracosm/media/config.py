"""What makes each kind of media, and what a piece costs: ``config/media.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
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


KEYS, WORLD, DIRECTED = "keys", "world", "directed"  # the kinds of scene, by their model
BUILT = (WORLD, DIRECTED)
# The directed scene's model, and what a second of it is booked at when the vendor's own
# list cannot be read: HappyOyster Directing, as the vendor listed it on 25 Dec 2026.
ACT_MODEL, ACT_USD = "reactor/happy-oyster-director", 0.035


def kind_of(model: str) -> str:
    """What kind of scene a model runs, from its name."""
    if "happy-oyster-director" in model:
        return DIRECTED
    return WORLD if "happy-oyster" in model else KEYS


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
    # A directed scene alone (the story's last act). Its moment waits this long for one of
    # its acts to be tapped, and an act tapped is left this long to play: ``seconds`` is
    # the two together. And how its world is asked for, in the model maker's own words.
    wait_seconds: int = 45
    act_seconds: int = 20
    layout: str = "Stable"  # how the camera moves: Stable | Fast
    narrative: str = "Normal"  # how the telling is pitched: Calm | Normal | Dramatic
    resolution: str = "720p"  # 480p | 720p

    @property
    def longest(self) -> int:
        """The longest a scene can be held at the vendor, whatever else happens."""
        return self.attach_seconds + self.seconds + self.grace_seconds

    @property
    def kind(self) -> str:
        """Which kind of model runs scenes: "directed" for one that plays a moment and
        is steered by sentences (HappyOyster Directing), "world" for one that builds a
        place once and lets it be travelled (HappyOyster Adventure), "keys" for one that
        keeps a picture moving by its words (LingBot). They are told of a place
        differently, started differently and steered differently, and everything that
        differs asks this."""
        return kind_of(self.model)

    @property
    def built(self) -> bool:
        """Whether the model builds its place once, from one paragraph and one picture,
        before anything plays (a world, a directed scene). Its picture then goes from the
        model's maker straight to the page, the vendor keeps no recording of it, and the
        half minute of building is on the vendor's clock."""
        return self.kind in BUILT

    @property
    def usual(self) -> int:
        """About how long a scene that plays is held at the vendor, for saying what one
        costs. A place that is built is built on the vendor's clock, after its page has
        joined. A directed scene is over once its act has played: its player is taken to
        choose in about a third of the time the moment would wait."""
        if self.kind == DIRECTED:
            return self.build_seconds + self.wait_seconds // 3 + self.act_seconds
        return self.seconds + (self.build_seconds if self.built else 15)


@dataclass(frozen=True)
class SteeredConfig:
    """The longer cutscene, made at the video vendor: which model, how long, how much."""

    model: str = "reactor/helios"
    steps: int = 12  # how long it runs: about twenty seconds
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
    act: WalkConfig = field(default_factory=lambda: _walk({"model": ACT_MODEL}))
    steered: SteeredConfig = field(default_factory=SteeredConfig)

    def walk_on(self, model: str | None) -> WalkConfig:
        """The settings a scene runs under: the game's own, unless it was made for the
        directed scene's model, or for some other model the game ran scenes on once."""
        if not model or model == self.walk.model:
            return self.walk
        return self.act if model == self.act.model else replace(self.walk, model=model)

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

    walk = dict(raw.get("walk") or {})
    act = dict(walk.get("act") or {})
    return MediaConfig(
        images=pieces("images"),
        clips=pieces("clips"),
        voices=pieces("voices"),
        safety=bool(defaults.get("safety", True)),
        expire_seconds=int(defaults.get("expire_seconds", 86_400)),
        daily_usd=float(defaults.get("daily_usd", 5.0)),
        keep_from=tuple(str(host).lower() for host in defaults.get("keep_from", ["fal.media"])),
        walk=_walk(walk),
        # The directed scene's own settings: the scene's, with whatever ``[walk.act]``
        # says in their place. It runs on its own model, so that the maker can try one
        # while stories keep the scene they have.
        act=_walk({**walk, "model": ACT_MODEL, "usd_per_second": ACT_USD, **act}),
        steered=_steered(dict(raw.get("steered") or {})),
    )


def _steered(raw: dict[str, Any]) -> SteeredConfig:
    base = SteeredConfig()

    def whole(name: str, least: int, most: int) -> int:
        return max(least, min(most, int(raw.get(name, getattr(base, name)))))

    return SteeredConfig(
        model=str(raw.get("model", base.model)),
        steps=whole("steps", 6, 30),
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

    def one_of(name: str, known: tuple[str, ...]) -> str:
        said = str(raw.get(name, getattr(base, name)))
        return said if said in known else str(getattr(base, name))

    model = str(raw.get("model", base.model))
    kind = kind_of(model)
    # A directed scene is as long as its moment may wait and its act may play, and no
    # other length is set for it. Its maker lets one run three minutes at most.
    wait, act = whole("wait_seconds", 10, 120), whole("act_seconds", 8, 60)
    return WalkConfig(
        model=model,
        # A world's maker lets one be travelled for two minutes at most.
        seconds=wait + act
        if kind == DIRECTED
        else whole("seconds", 30, 120 if kind == WORLD else 180),
        wait_seconds=wait,
        act_seconds=act,
        layout=one_of("layout", ("Stable", "Fast")),
        narrative=one_of("narrative", ("Calm", "Normal", "Dramatic")),
        resolution=one_of("resolution", ("480p", "720p")),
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
