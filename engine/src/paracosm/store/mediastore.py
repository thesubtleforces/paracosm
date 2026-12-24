"""Pictures a table keeps.

A picture the vendor made is the vendor's to delete, a day after it was made, and most
pictures are of the moment and are let go with it. A few are made to be kept: the picture
a story opens on, the one it ends on, the chapters of its chronicle. Those are copied
here, into the table's own folder beside the story they belong to, and handed only to
whoever sits at that table.

A kept picture goes when its story is deleted, and the whole folder goes with its table.
They are not in the nightly backup, which holds every story's words and none of its
pictures: thirty nights of every picture ever kept would be most of a disk.
"""

from __future__ import annotations

import hashlib
import re
import shutil
from collections.abc import Iterable
from pathlib import Path

from paracosm.ids import CAMPAIGN, is_id
from paracosm.store.tables import KEPT_DIR, table_folder

MAX_BYTES = 6 * 1024 * 1024  # one picture
MOST_PER_STORY = 40
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
TYPES = {extension: kind for kind, extension in EXTENSIONS.items()}
NAME_RE = re.compile(r"^[a-f0-9]{32}\.(jpg|png|webp)$")


def _is_picture(data: bytes, extension: str) -> bool:
    """Whether the bytes begin as a file of that kind does. What is kept is handed back
    as a picture, so it had better be one."""
    if extension == "jpg":
        return data.startswith(b"\xff\xd8\xff")
    if extension == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _kind(data: bytes, content_type: str) -> str | None:
    """The extension of a picture fit to keep, by what it says it is and how it begins.
    None for anything that is not one, or is too large."""
    extension = EXTENSIONS.get(content_type.split(";")[0].strip().lower())
    if extension is None or not data or len(data) > MAX_BYTES or not _is_picture(data, extension):
        return None
    return extension


def _put(folder: Path, name: str, data: bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{name}.part"
    partial.write_bytes(data)
    partial.replace(folder / name)  # there in full, or not there


def _found(folder: Path, name: str) -> Path | None:
    """A kept picture by its name, and nothing else a name might be made to reach."""
    if not NAME_RE.match(name):
        return None
    path = folder / name
    return path if path.is_file() and not path.is_symlink() else None


def _read(path: Path | None) -> tuple[bytes, str] | None:
    """A kept picture and what kind of file it is. None for one that is not there, or
    that went between being found and being read: its story deleted, its hero let go."""
    if path is None:
        return None
    try:
        return path.read_bytes(), TYPES[path.suffix[1:]]
    except OSError:
        return None


def whole(path: Path | None) -> tuple[bytes, str] | None:
    """A picture that ships with the game or was drawn beside a plan, read whole, and what
    kind of file it is. None for one that is not there, is not a file of its own, or is
    not a picture of the kind its name says."""
    if path is None or path.suffix[1:] not in TYPES or path.is_symlink() or not path.is_file():
        return None
    found = _read(path)
    return found if found is not None and _is_picture(found[0], path.suffix[1:]) else None


def _story_folder(home: Path, table_id: str, campaign_id: str) -> Path | None:
    if not is_id(campaign_id, CAMPAIGN):
        return None
    return table_folder(home, table_id) / KEPT_DIR / campaign_id


def keep(home: Path, table_id: str, campaign_id: str, data: bytes, content_type: str) -> str | None:
    """Keep one picture beside its story. Returns the name it is kept under, or None when
    it is not a picture, is too large, or the story has kept all it may. The name is made
    from the picture itself, so keeping the same one twice keeps one."""
    extension = _kind(data, content_type)
    folder = _story_folder(home, table_id, campaign_id)
    if extension is None or folder is None or not table_folder(home, table_id).is_dir():
        return None
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{extension}"
    if (folder / name).is_file():
        return name
    if folder.is_dir() and sum(1 for _ in folder.iterdir()) >= MOST_PER_STORY:
        return None
    _put(folder, name, data)
    return name


def kept(home: Path, table_id: str, campaign_id: str) -> list[Path]:
    """Everything kept beside one story, in the order of its names."""
    folder = _story_folder(home, table_id, campaign_id)
    return sorted(folder.iterdir()) if folder is not None and folder.is_dir() else []


def find(home: Path, table_id: str, campaign_id: str, name: str) -> Path | None:
    """Where a kept picture is, if this table has kept one by that name for that story."""
    folder = _story_folder(home, table_id, campaign_id)
    return _found(folder, name) if folder is not None else None


def read(home: Path, table_id: str, campaign_id: str, name: str) -> tuple[bytes, str] | None:
    """A kept picture and what kind of file it is."""
    return _read(find(home, table_id, campaign_id, name))


def drop_story(home: Path, table_id: str, campaign_id: str) -> int:
    """Delete every picture kept for one story. Returns how many there were."""
    folder = _story_folder(home, table_id, campaign_id)
    if folder is None or not folder.is_dir() or folder.is_symlink():
        return 0
    count = sum(1 for path in folder.iterdir() if path.is_file())
    shutil.rmtree(folder)
    return count


# -- the faces of heroes players made ------------------------------------------------------------

FACES_DIR = "heroes"  # one folder for them all


def keep_face(home: Path, data: bytes, content_type: str, whose: str) -> str | None:
    """Keep the face of a hero a player made. Returns the name it is kept under, or None
    when it is not a picture or is too large. It is a player's, not a story's: it is found
    again by the name written beside their hero, wherever their account goes.

    The name is made from the picture and from ``whose`` it is (one hero, made at one
    moment): two heroes never share a file, whatever their pictures are, so that one let
    go takes nothing of the other's."""
    extension = _kind(data, content_type)
    if extension is None:
        return None
    name = f"{hashlib.sha256(whose.encode('utf-8') + data).hexdigest()[:32]}.{extension}"
    _put(home / FACES_DIR, name, data)
    return name


def find_face(home: Path, name: str) -> Path | None:
    """Where the kept face of a player's own hero is, if there is one by that name."""
    return _found(home / FACES_DIR, name)


def read_face(home: Path, name: str) -> tuple[bytes, str] | None:
    return _read(find_face(home, name))


def drop_face(home: Path, name: str) -> None:
    """A hero forgotten, or another described in their place: the face goes with them."""
    path = find_face(home, name)
    if path is not None:
        path.unlink(missing_ok=True)  # two who drop it at once have both dropped it


def sweep_faces(home: Path, named: Iterable[str], before: float) -> int:
    """Take away what is in the faces' folder and is nobody's: anything no hero's record
    names, last written before ``before``. Returns how many went. A face is written
    down the moment after it is kept, so one that is newer than that is left alone."""
    folder = home / FACES_DIR
    if not folder.is_dir():
        return 0
    keep, gone = set(named), 0
    for path in folder.iterdir():
        if path.name in keep or path.is_dir() or path.lstat().st_mtime >= before:
            continue
        path.unlink(missing_ok=True)
        gone += 1
    return gone
