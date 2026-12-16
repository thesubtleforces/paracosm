"""The app's web build, served beside the API from the same address.

The build is plain files made ahead of time (``site/`` in the repository). They are read
into memory once, at start, and a request is answered from that list and from nothing
else. A path that is not on the list is not looked for on disk, so there is no way to
climb out of the folder, and nothing a request says ever reaches the file system.

Serving the pages from the API's own address means the outside needs one way in (one
tunnel), the pages need no permission to call the API, and the server needs no Node.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

# Only what a web build is made of. A file of any other kind in the folder is not served.
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
}
# A file under these has its contents' fingerprint in its name, so it never changes.
NAMED_BY_CONTENT = ("/_expo/static/", "/assets/")
FOREVER = "public, max-age=31536000, immutable"
CHECK_EACH_TIME = "no-cache"  # a page: kept by the browser, asked about every time
MAX_FILES = 2000
MAX_BYTES = 40 * 1024 * 1024
FRONT = "/index.html"
NOT_FOUND = "/+not-found.html"


class SiteError(ValueError):
    pass


@dataclass(frozen=True)
class Page:
    body: bytes
    content_type: str
    etag: str
    cache: str


class Site:
    """A folder of pages, held in memory."""

    def __init__(self, pages: dict[str, Page]) -> None:
        self.pages = pages
        self.missing = pages.get(NOT_FOUND)

    def __len__(self) -> int:
        return len({id(page) for page in self.pages.values()})

    def find(self, path: str) -> Page | None:
        """The page at a request's path, or None. ``/story`` and ``/story/`` are
        ``story.html``; ``/`` is the front page."""
        try:
            asked = unquote(path, errors="strict")
        except UnicodeDecodeError:
            return None
        if len(asked) > 1:
            asked = asked.rstrip("/")
        return self.pages.get(asked or "/")

    @classmethod
    def load(cls, folder: Path) -> Site | None:
        """The site in a folder, or None when there is no site there. A folder too large
        to be a web build is refused: it is the wrong folder."""
        folder = Path(folder)
        if not (folder / FRONT.lstrip("/")).is_file():
            return None
        pages: dict[str, Page] = {}
        total = 0
        for path in sorted(folder.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue  # a link could point anywhere: only real files in the folder
            kind = TYPES.get(path.suffix.lower())
            if kind is None:
                continue
            body = path.read_bytes()
            total += len(body)
            if len(pages) >= MAX_FILES or total > MAX_BYTES:
                raise SiteError(f"{folder} is too large to be the app's web build")
            name = "/" + path.relative_to(folder).as_posix()
            pages[name] = Page(
                body=body,
                content_type=kind,
                etag='"' + hashlib.sha256(body).hexdigest()[:20] + '"',
                cache=FOREVER if name.startswith(NAMED_BY_CONTENT) else CHECK_EACH_TIME,
            )
        # A page answers at its own name without the ending, and the front page at "/".
        for name, page in list(pages.items()):
            if name.endswith(".html"):
                pages.setdefault(name[: -len(".html")], page)
        pages["/"] = pages[FRONT]
        return cls(pages)
