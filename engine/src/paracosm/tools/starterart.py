"""The starter worlds' opening pictures: made once, kept beside each world, shown for free.

A stranger's first scene should have a picture, and showing it should cost nothing however
many strangers there are. So each starter world's opening picture is made once by the
maker, with the key-art model, from the world's own style and opening line, and is kept in
the world's folder with the rest of it. The game hands the file to a platform the first
time it is needed and uses the platform's own name for it ever after.

    paracosm worlds art            every starter world that has no picture yet
    paracosm worlds art --force    make them all again
"""

from __future__ import annotations

import importlib
import io
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paracosm.app import Services
from paracosm.game.worlds import WorldLibrary
from paracosm.llm.costs import BudgetExceeded
from paracosm.media.config import MediaConfig
from paracosm.media.fal import Fal, MediaError
from paracosm.media.prompts import picture_prompt
from paracosm.media.studio import OPENING_FILE, _url_of

MAX_WIDTH = 1280
QUALITY = 86


@dataclass(frozen=True)
class Art:
    world_id: str
    status: str  # made | kept | failed
    detail: str = ""


def fetch(url: str, timeout: float = 60.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        data: bytes = response.read()
    return data


def lighter(data: bytes) -> bytes:
    """The same picture at a size fit to ship with the game, where the means are to hand.
    Without them the picture is kept as the vendor made it."""
    try:
        # Not something the game needs: found by name, so nothing has to be installed.
        pillow: Any = importlib.import_module("PIL.Image")
    except ImportError:
        return data
    try:
        image = pillow.open(io.BytesIO(data)).convert("RGB")
        if image.width > MAX_WIDTH:
            image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    except Exception:  # whatever it is, it is kept as it came
        return data
    return out.getvalue()


def make_starter_art(
    svc: Services,
    library: WorldLibrary,
    fal: Fal,
    config: MediaConfig,
    worlds_dir: Path,
    *,
    only: Sequence[str] = (),
    force: bool = False,
    line: str = "starter_content",
    download: Callable[[str], bytes] = fetch,
    say: Callable[[str], None] = print,
) -> list[Art]:
    piece = config.piece("key_art")
    assert piece is not None, "the price list has no key art"
    results: list[Art] = []
    for world in library.all():
        if only and world.id not in only:
            continue
        path = worlds_dir / world.id / OPENING_FILE
        if path.exists() and not force:
            results.append(Art(world.id, "kept"))
            continue
        prompt = picture_prompt(world.style, world.opening.picture)
        payload = {
            "prompt": prompt,
            "image_size": {
                "width": int(piece.options.get("width", 1024)),
                "height": int(piece.options.get("height", 768)),
            },
            "enable_prompt_expansion": False,
            "enable_safety_checker": config.safety,
            "output_format": "jpeg",
            "num_images": 1,
        }
        began = svc.clock.monotonic()
        try:
            svc.ledger.check(line, piece.cost())
            result = fal.run(piece.endpoint, payload, wait_seconds=max(90.0, piece.wait_seconds),
                             expire_seconds=3600)  # fmt: skip
            url = _url_of(result)
            if not url or any(result.get("has_nsfw_concepts") or []):
                raise MediaError("no picture came back")
            data = lighter(download(url))
        except (MediaError, BudgetExceeded, OSError) as exc:
            results.append(Art(world.id, "failed", f"{type(exc).__name__}: {str(exc)[:120]}"))
            say(f"{world.id}: not made ({type(exc).__name__})")
            continue
        svc.ledger.record(
            budget=line, kind="image", cost_usd=piece.cost(), role="key_art",
            model=piece.endpoint, units=1.0,
            latency_ms=int((svc.clock.monotonic() - began) * 1000), note=f"opening: {world.id}",
        )  # fmt: skip
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        partial.write_bytes(data)
        partial.replace(path)
        results.append(Art(world.id, "made", f"{len(data) // 1024} KB"))
        say(f"{world.id}: made ({len(data) // 1024} KB)")
    return results
