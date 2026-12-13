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


def _story_folder(home: Path, table_id: str, campaign_id: str) -> Path | None:
    if not is_id(campaign_id, CAMPAIGN):
        return None
    return table_folder(home, table_id) / KEPT_DIR / campaign_id


def keep(home: Path, table_id: str, campaign_id: str, data: bytes, content_type: str) -> str | None:
    """Keep one picture beside its story. Returns the name it is kept under, or None when
    it is not a picture, is too large, or the story has kept all it may. The name is made
    from the picture itself, so keeping the same one twice keeps one."""
    extension = EXTENSIONS.get(content_type.split(";")[0].strip().lower())
    folder = _story_folder(home, table_id, campaign_id)
    if extension is None or folder is None or not data or len(data) > MAX_BYTES:
        return None
    if not _is_picture(data, extension) or not table_folder(home, table_id).is_dir():
        return None
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{extension}"
    path = folder / name
    if path.is_file():
        return name
    folder.mkdir(parents=True, exist_ok=True)
    if sum(1 for _ in folder.iterdir()) >= MOST_PER_STORY:
        return None
    partial = folder / f"{name}.part"
    partial.write_bytes(data)
    partial.replace(path)  # there in full, or not there
    return name


def find(home: Path, table_id: str, campaign_id: str, name: str) -> Path | None:
    """Where a kept picture is, if this table has kept one by that name for that story."""
    folder = _story_folder(home, table_id, campaign_id)
    if folder is None or not NAME_RE.match(name):
        return None
    path = folder / name
    return path if path.is_file() and not path.is_symlink() else None


def read(home: Path, table_id: str, campaign_id: str, name: str) -> tuple[bytes, str] | None:
    """A kept picture and what kind of file it is."""
    path = find(home, table_id, campaign_id, name)
    if path is None:
        return None
    return path.read_bytes(), TYPES[name.rsplit(".", 1)[1]]


def drop_story(home: Path, table_id: str, campaign_id: str) -> int:
    """Delete every picture kept for one story. Returns how many there were."""
    folder = _story_folder(home, table_id, campaign_id)
    if folder is None or not folder.is_dir() or folder.is_symlink():
        return 0
    count = sum(1 for path in folder.iterdir() if path.is_file())
    shutil.rmtree(folder)
    return count
