"""What makes each kind of media, and what a piece costs: ``config/media.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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

    def piece(self, name: str) -> Piece | None:
        return self.images.get(name) or self.clips.get(name) or self.voices.get(name)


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
    )
