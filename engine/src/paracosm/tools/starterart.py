"""The starter worlds' own pictures: made once, kept beside each world, shown for free.

A stranger's first scene should have a picture, and showing it should cost nothing however
many strangers there are. So each starter world's opening picture is made once by the
maker, with the key-art model, from the world's own style and opening line, and is kept in
the world's folder with the rest of it. The game hands the file to a platform the first
time it is needed and uses the platform's own name for it ever after.

So is the face of each of its ready heroes, from the hero's look in the world's file: it
is what the app shows where a player chooses who to play, and on the hero's sheet.

The people a hero meets are another matter. Who they are is written into a story's hidden
plan, and every installation writes its own plans: so their faces are drawn on the machine
that wrote the plan, and kept in its data folder beside the plan (``media/faces.py``).

    paracosm worlds art              every picture a starter world has not got yet
    paracosm worlds art --faces      only the heroes' faces
    paracosm worlds art --openings   only the opening pictures
    paracosm worlds art --people     only the faces of the people in this machine's plans
    paracosm worlds art --maps       only the maps of this machine's plans
    paracosm worlds art --force      make them again

A story's map is this machine's own for the same reason its people's faces are: the places
are in its plan (``media/maps.py``).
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
from paracosm.media import faces as people
from paracosm.media import maps
from paracosm.media.config import MediaConfig, Piece
from paracosm.media.fal import Fal, MediaError, MediaRefused
from paracosm.media.prompts import COVER, map_prompt, picture_prompt, portrait_prompt
from paracosm.media.studio import OPENING_FILE, _url_of
from paracosm.safety.classifier import classify

MAX_WIDTH = 1280
QUALITY = 86
# A story's own picture is asked for painted to its edges, and one in eight still came
# back with the thin border of a print round it. In the app the border falls outside the
# frame (the bleed); a chat shows the picture whole. So a sliver is cut from every side.
OPENING_TRIM = 0.02  # of each side
# A face is shown small, and there are six to a story: it is kept small. It is shown in
# an arch, cut to the arch's edge, so the edge of the paper or the print it was drawn on
# is trimmed away first: a hand-made style draws its own margins. Nothing is trimmed from
# the top, where the head is; what the sides lose, the bottom loses twice, and the face
# stays square.
FACE_WIDTH = 512
FACE_QUALITY = 82
FACE_TRIM = 0.08  # of each side
MAX_FACES = 9  # hero-1.jpg to hero-9.jpg: what the app is ever served
# A map is kept at the size it was drawn, and lighter where the means are to hand: the
# vendor's own file is three quarters of a megabyte, and every phone that opens the
# story's table fetches it whole.
MAP_WIDTH = 768
MAP_QUALITY = 84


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
    data: bytes, width: int = MAX_WIDTH, quality: int = QUALITY, trim: float = 0.0,
    keep_top: bool = False,
) -> bytes:  # fmt: skip
    """The same picture at a size fit to ship with the game, where the means are to hand.
    Without them the picture is kept as the vendor made it. ``trim`` is the share of each
    side that is cut away first; with ``keep_top`` none of it comes off the top, and the
    bottom gives up the top's share as well as its own."""
    try:
        # Not something the game needs: found by name, so nothing has to be installed.
        pillow: Any = importlib.import_module("PIL.Image")
    except ImportError:
        return data
    try:
        image = pillow.open(io.BytesIO(data)).convert("RGB")
        if trim > 0:
            across, down = round(image.width * trim), round(image.height * trim)
            top, bottom = (0, 2 * down) if keep_top else (down, down)
            image = image.crop((across, top, image.width - across, image.height - bottom))
        if image.width > width:
            image = image.resize((width, round(image.height * width / image.width)))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
    except Exception:  # whatever it is, it is kept as it came
        return data
    return out.getvalue()


def _draw(
    svc: Services,
    fal: Fal,
    config: MediaConfig,
    piece: Piece,
    prompt: str,
    line: str,
    download: Callable[[str], bytes],
) -> bytes:
    """One picture from the vendor, as it came. Raises when none can be had, or when the
    line it would be booked to has no room for it."""
    # The shape the game itself asks for a piece at. This tool once asked for a size of
    # its own, of a model that takes a shape and not a size: left to choose, the model drew
    # eight stories' own pictures in five shapes, two of them tall, and a tall picture in
    # the wide frame a story opens under showed its middle two fifths.
    payload = {
        "prompt": prompt,
        **piece.shape(),
        "enable_prompt_expansion": False,
        "enable_safety_checker": config.safety,
        "output_format": "jpeg",
        "num_images": 1,
    }
    svc.ledger.check(line, piece.cost())
    result = fal.run(piece.endpoint, payload,
                     wait_seconds=max(90.0, piece.wait_seconds),
                     expire_seconds=3600)  # fmt: skip
    url = _url_of(result)
    if not url or any(result.get("has_nsfw_concepts") or []):
        raise MediaError("no picture came back")
    return download(url)


def _keep(path: Path, data: bytes) -> None:
    """There in full, or not there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_bytes(data)
    partial.replace(path)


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
            # A story's own picture stands in the shelf's arch and under its opening.
            prompt = picture_prompt(world.style, world.opening.picture, frame=COVER)
            wanted.append((OPENING_FILE, key_art, prompt, MAX_WIDTH, QUALITY, OPENING_TRIM))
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
            began = svc.clock.monotonic()
            try:
                made = _draw(svc, fal, config, piece, prompt, line, download)
                data = lighter(made, width, quality, trim, keep_top=file != OPENING_FILE)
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
            _keep(path, data)
            results.append(Art(world.id, "made", f"{len(data) // 1024} KB", file))
            say(f"{name}: made ({len(data) // 1024} KB)")
    return results


def people_wanted(library: WorldLibrary, spines_dir: Path, only: Sequence[str] = ()) -> int:
    """How many faces of the people in this machine's plans are still to be drawn."""
    return sum(
        1
        for world in library.all()
        if not only or world.id in only
        for look in _drawable(library, world.id)
        if not people.current(spines_dir, world.id, people.face_name(world.style, look))
    )


def draw_people(
    svc: Services,
    library: WorldLibrary,
    fal: Fal,
    spines_dir: Path,
    *,
    say: Callable[[str], None] = print,
    config: MediaConfig | None = None,
    download: Callable[[str], bytes] = fetch,
) -> tuple[int, int]:
    """Draw whichever faces of the people in this machine's plans are missing, saying so
    in a line before and a line after. Returns how many were drawn and how many were not.
    Nothing is drawn, and nothing said, where there are none to draw or the maker has
    chosen that faces are not drawn here (the setting ``faces.people``)."""
    from paracosm.media.config import load_media

    if svc.config.people_faces != people.EVERYONE:
        return 0, 0
    wanted = people_wanted(library, spines_dir)
    if not wanted:
        return 0, 0
    config = config or load_media()
    piece = config.piece("portrait")
    assert piece is not None, "the price list has no portrait"
    cents = max(1, round(wanted * piece.cost() * 100))
    say(
        f"\nDrawing the faces of the people in the stories ({wanted} "
        f"{'face' if wanted == 1 else 'faces'}, about {cents} "
        f"{'cent' if cents == 1 else 'cents'}). Each is shown once a story has met them..."
    )
    made = make_people_faces(svc, library, fal, config, spines_dir, say=lambda line: None,
                             download=download)  # fmt: skip
    drawn = sum(art.status == "made" for art in made)
    failed = [art for art in made if art.status == "failed"]
    line = f"  {drawn} drawn"
    if failed:
        line += (
            f", {len(failed)} not: {failed[0].detail}. The next update tries again; "
            "`paracosm worlds art --people` does it now"
        )
    say(line + ".")
    return drawn, len(failed)


def _why(exc: Exception) -> str:
    """Why a face was not drawn, in words for whoever runs the game."""
    if isinstance(exc, BudgetExceeded):
        return "the budget line they are booked to has no room left"
    if isinstance(exc, MediaRefused):
        return "the picture service would not draw it"
    if isinstance(exc, MediaError):
        return "the picture service could not be reached"
    return "the picture could not be fetched"


def _drawable(library: WorldLibrary, world_id: str) -> list[str]:
    """The looks a story's plan gives its people, each once. A plan written before looks
    were asked for gives none, and nobody is drawn from nothing."""
    spine = library.spine(world_id)
    looks: list[str] = []
    for person in spine.people if spine is not None else []:
        if person.look.strip() and person.look not in looks:
            looks.append(person.look)
    return looks


def make_people_faces(
    svc: Services,
    library: WorldLibrary,
    fal: Fal,
    config: MediaConfig,
    spines_dir: Path,
    *,
    only: Sequence[str] = (),
    force: bool = False,
    line: str = "starter_content",
    download: Callable[[str], bytes] = fetch,
    say: Callable[[str], None] = print,
) -> list[Art]:
    """Draw the face of each person in each story's plan, where there is none yet (or
    again, with ``force``), and keep it in the data folder beside the plan.

    Nothing of the plan is said aloud or written down on the way: a face is spoken of by
    its story and its place in the plan, never by a name. A look that is not one to draw
    is left undrawn, as a scene's picture would be.
    """
    piece = config.piece("portrait")
    assert piece is not None, "the price list has no portrait"
    results: list[Art] = []
    for world in library.all():
        if only and world.id not in only:
            continue
        for n, look in enumerate(_drawable(library, world.id)):
            file = people.face_name(world.style, look)
            name = f"{world.id}, person {n + 1}"
            if people.current(spines_dir, world.id, file) and not force:
                results.append(Art(world.id, "kept", file=file))
                continue
            prompt = portrait_prompt(world.style, look, hero=False)
            if classify(prompt, "world_prompt") is not None:
                results.append(Art(world.id, "failed", "the look is not one to draw", file))
                say(f"{name}: not drawn (the look is not one to draw)")
                continue
            began = svc.clock.monotonic()
            try:
                # Kept untrimmed: whoever shows a face enlarges it past its paper's edge
                # (``faces.ZOOM``), so a machine without the means to trim shows the same.
                data = lighter(_draw(svc, fal, config, piece, prompt, line, download),
                               FACE_WIDTH, FACE_QUALITY)  # fmt: skip
            except (MediaError, BudgetExceeded, OSError) as exc:
                results.append(Art(world.id, "failed", _why(exc), file))
                say(f"{name}: not drawn ({_why(exc)})")
                continue
            svc.ledger.record(
                budget=line, kind="image", cost_usd=piece.cost(), role="portrait",
                model=piece.endpoint, units=1.0,
                latency_ms=int((svc.clock.monotonic() - began) * 1000),
                note=f"face: {name}",
            )  # fmt: skip
            _keep(people.folder(spines_dir, world.id) / file, data)
            people.note_framed(spines_dir, world.id, file)
            results.append(Art(world.id, "made", f"{len(data) // 1024} KB", file))
            say(f"{name}: drawn ({len(data) // 1024} KB)")
    return results


# -- the maps of this machine's plans ----------------------------------------------------------


def _map_of(library: WorldLibrary, world_id: str) -> tuple[str, str] | None:
    """A story's map as the file it is kept in and what it is asked for with, where its
    plan has the places to draw one from. A plan written before places has none."""
    world, spine = library.get(world_id), library.spine(world_id)
    if world is None or spine is None or not maps.mappable(spine.places):
        return None
    laid = [(maps.WHERE[place.at], place.look) for place in spine.places]
    return maps.map_name(world.style, spine.places), map_prompt(world.style, laid)


def maps_wanted(library: WorldLibrary, spines_dir: Path) -> int:
    """How many of this machine's plans have places and no map drawn from them yet."""
    wanted = 0
    for world in library.all():
        found = _map_of(library, world.id)
        if found is not None and maps.find(spines_dir, world.id, found[0]) is None:
            wanted += 1
    return wanted


def draw_maps(
    svc: Services,
    library: WorldLibrary,
    fal: Fal,
    spines_dir: Path,
    *,
    say: Callable[[str], None] = print,
    config: MediaConfig | None = None,
    download: Callable[[str], bytes] = fetch,
) -> tuple[int, int]:
    """Draw whichever maps of this machine's plans are missing, saying so in a line
    before and a line after. Returns how many were drawn and how many were not. Nothing
    is drawn, and nothing said, where there are none to draw or the maker has chosen
    that maps are not drawn here (the setting ``maps.drawn``)."""
    from paracosm.media.config import load_media

    if not svc.config.maps_drawn:
        return 0, 0
    wanted = maps_wanted(library, spines_dir)
    if not wanted:
        return 0, 0
    config = config or load_media()
    piece = config.piece("map")
    assert piece is not None, "the price list has no map"
    cents = round(wanted * piece.cost() * 100)
    say(
        f"\nDrawing the stories' maps ({wanted} {'map' if wanted == 1 else 'maps'}, about "
        f"{cents} {'cent' if cents == 1 else 'cents'}). Each is lit in the app as its "
        "places are reached..."
    )
    made = make_maps(svc, library, fal, config, spines_dir, say=lambda line: None,
                     download=download)  # fmt: skip
    drawn = sum(art.status == "made" for art in made)
    failed = [art for art in made if art.status == "failed"]
    line = f"  {drawn} drawn"
    if failed:
        line += (
            f", {len(failed)} not: {failed[0].detail}. The next update tries again; "
            "`paracosm worlds art --maps` does it now"
        )
    say(line + ".")
    return drawn, len(failed)


def make_maps(
    svc: Services,
    library: WorldLibrary,
    fal: Fal,
    config: MediaConfig,
    spines_dir: Path,
    *,
    only: Sequence[str] = (),
    force: bool = False,
    line: str = "starter_content",
    download: Callable[[str], bytes] = fetch,
    say: Callable[[str], None] = print,
) -> list[Art]:
    """Draw the map of each story whose plan has places, where there is none yet (or
    again, with ``force``), and keep it in the data folder beside the plan.

    Nothing of the plan is said aloud or written down on the way: a map is spoken of by
    its story, never by a place. Places that are not ones to draw are left undrawn, as
    a scene's picture would be.
    """
    piece = config.piece("map")
    assert piece is not None, "the price list has no map"
    results: list[Art] = []
    for world in library.all():
        found = _map_of(library, world.id) if not only or world.id in only else None
        if found is None:
            continue
        file, prompt = found
        if maps.find(spines_dir, world.id, file) is not None and not force:
            results.append(Art(world.id, "kept", file=file))
            continue
        if classify(prompt, "world_prompt") is not None:
            results.append(Art(world.id, "failed", "its places are not ones to draw", file))
            say(f"{world.id}: the map not drawn (its places are not ones to draw)")
            continue
        began = svc.clock.monotonic()
        try:
            data = lighter(_draw(svc, fal, config, piece, prompt, line, download),
                           MAP_WIDTH, MAP_QUALITY)  # fmt: skip
        except (MediaError, BudgetExceeded, OSError) as exc:
            results.append(Art(world.id, "failed", _why(exc), file))
            say(f"{world.id}: the map not drawn ({_why(exc)})")
            continue
        svc.ledger.record(
            budget=line, kind="image", cost_usd=piece.cost(), role="map",
            model=piece.endpoint, units=1.0,
            latency_ms=int((svc.clock.monotonic() - began) * 1000),
            note=f"map: {world.id}",
        )  # fmt: skip
        _keep(maps.folder(spines_dir, world.id) / file, data)
        results.append(Art(world.id, "made", f"{len(data) // 1024} KB", file))
        say(f"{world.id}: the map drawn ({len(data) // 1024} KB)")
    return results
