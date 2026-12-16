"""The starter worlds' own pictures: made once, kept beside each world, shown for free.

A stranger's first scene should have a picture, and showing it should cost nothing however
many strangers there are. So each starter world's opening picture is made once by the
maker, with the key-art model, from the world's own style and opening line, and is kept in
the world's folder with the rest of it. The game hands the file to a platform the first
time it is needed and uses the platform's own name for it ever after.

So is the face of each of its ready heroes, from the hero's look in the world's file: it
is what the app shows where a player chooses who to play, and on the hero's sheet.

    paracosm worlds art              every picture a starter world has not got yet
    paracosm worlds art --faces      only the heroes' faces
    paracosm worlds art --openings   only the opening pictures
    paracosm worlds art --force      make them again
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
from paracosm.media.prompts import picture_prompt, portrait_prompt
from paracosm.media.studio import OPENING_FILE, _url_of

MAX_WIDTH = 1280
QUALITY = 86
# A face is shown small, and there are six to a story: it is kept small. It is shown in
# an arch, cut to the arch's edge, so the edge of the paper or the print it was drawn on
# is trimmed away first: a hand-made style draws its own margins.
FACE_WIDTH = 512
FACE_QUALITY = 82
FACE_TRIM = 0.08  # of each side
MAX_FACES = 9  # hero-1.jpg to hero-9.jpg: what the app is ever served


def face_file(n: int) -> str:
    """The file a hero's face is kept in. ``n`` counts the story's cast from nought."""
    return f"hero-{n + 1}.jpg"


@dataclass(frozen=True)
class Art:
    world_id: str
    status: str  # made | kept | failed
    detail: str = ""
    file: str = OPENING_FILE


def fetch(url: str, timeout: float = 60.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        data: bytes = response.read()
    return data


def lighter(
    data: bytes, width: int = MAX_WIDTH, quality: int = QUALITY, trim: float = 0.0
) -> bytes:
    """The same picture at a size fit to ship with the game, where the means are to hand.
    Without them the picture is kept as the vendor made it. ``trim`` is the share of each
    side that is cut away first."""
    try:
        # Not something the game needs: found by name, so nothing has to be installed.
        pillow: Any = importlib.import_module("PIL.Image")
    except ImportError:
        return data
    try:
        image = pillow.open(io.BytesIO(data)).convert("RGB")
        if trim > 0:
            across, down = round(image.width * trim), round(image.height * trim)
            image = image.crop((across, down, image.width - across, image.height - down))
        if image.width > width:
            image = image.resize((width, round(image.height * width / image.width)))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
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
    openings: bool = True,
    faces: bool = True,
    line: str = "starter_content",
    download: Callable[[str], bytes] = fetch,
    say: Callable[[str], None] = print,
) -> list[Art]:
    """Make each starter world's opening picture and its heroes' faces, where it has none
    yet (or again, with ``force``). One that cannot be made leaves the old one standing."""
    key_art, portrait = config.piece("key_art"), config.piece("portrait")
    assert key_art is not None and portrait is not None, "the price list has no key art or portrait"
    results: list[Art] = []
    for world in library.all():
        if only and world.id not in only:
            continue
        wanted: list[tuple[str, Any, str, int, int, float]] = []
        if openings:
            prompt = picture_prompt(world.style, world.opening.picture)
            wanted.append((OPENING_FILE, key_art, prompt, MAX_WIDTH, QUALITY, 0.0))
        if faces:
            for n, hero in enumerate(world.cast[:MAX_FACES]):
                if hero.look.strip():  # nobody is drawn from nothing
                    prompt = portrait_prompt(world.style, hero.look)
                    wanted.append(
                        (face_file(n), portrait, prompt, FACE_WIDTH, FACE_QUALITY, FACE_TRIM)
                    )
        for file, piece, prompt, width, quality, trim in wanted:
            path = worlds_dir / world.id / file
            name = f"{world.id}/{file}"
            if path.exists() and not force:
                results.append(Art(world.id, "kept", file=file))
                continue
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
                result = fal.run(piece.endpoint, payload,
                                 wait_seconds=max(90.0, piece.wait_seconds),
                                 expire_seconds=3600)  # fmt: skip
                url = _url_of(result)
                if not url or any(result.get("has_nsfw_concepts") or []):
                    raise MediaError("no picture came back")
                data = lighter(download(url), width, quality, trim)
            except (MediaError, BudgetExceeded, OSError) as exc:
                detail = f"{type(exc).__name__}: {str(exc)[:120]}"
                results.append(Art(world.id, "failed", detail, file))
                say(f"{name}: not made ({type(exc).__name__})")
                continue
            svc.ledger.record(
                budget=line, kind="image", cost_usd=piece.cost(),
                role="key_art" if file == OPENING_FILE else "portrait",
                model=piece.endpoint, units=1.0,
                latency_ms=int((svc.clock.monotonic() - began) * 1000),
                note=f"{'opening' if file == OPENING_FILE else 'face'}: {name}",
            )  # fmt: skip
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".partial")
            partial.write_bytes(data)
            partial.replace(path)
            results.append(Art(world.id, "made", f"{len(data) // 1024} KB", file))
            say(f"{name}: made ({len(data) // 1024} KB)")
    return results
