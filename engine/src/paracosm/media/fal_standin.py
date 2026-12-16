"""A stand-in for the picture vendor, speaking its queue as the game's own client asks it
(``paracosm.media.fal.Fal``). For the app's browser test and for trying a screen by hand:
it spends nothing and reaches nobody.

What it gives back is not drawn. Each picture asked for is answered, a moment later, with
the address of one the game already serves: a starter world's own opening picture. The
moment matters more than the picture. A real one arrives some seconds after its scene's
words, and a screen that keeps the picture's place over the scene can only be seen doing
so against something that makes it wait.

Anything that is not a picture (a clip, a voice) it refuses, as the vendor refuses what
it cannot make: the scene then goes without, as it would.
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Sequence
from typing import Any

from paracosm.clock import Clock
from paracosm.media.fal import DONE, QUEUE
from paracosm.net import HttpError

KEY = "standin-pictures-key"
WAIT_SECONDS = 1.2  # how long after it was asked for a picture is ready


class StandinPictures:
    """The vendor's queue, in memory. Handed to ``Fal`` as its ``http``."""

    def __init__(
        self, clock: Clock, pictures: Sequence[str], *, wait_seconds: float = WAIT_SECONDS
    ) -> None:
        if not pictures:
            raise ValueError("a stand-in needs at least one picture to answer with")
        self.clock = clock
        self.wait_seconds = wait_seconds
        self._pictures = itertools.cycle(tuple(pictures))
        self._lock = threading.Lock()
        self._ready: dict[str, tuple[float, str]] = {}  # by ticket: when, and which picture
        self._count = 0
        self.asked: list[dict[str, Any]] = []  # every picture asked for, as it was asked

    def __call__(
        self, method: str, url: str, *, body: Any = None, **_: Any
    ) -> tuple[int, dict[str, str], Any]:
        if not url.startswith(QUEUE + "/"):
            raise HttpError(404, "no such address")
        path = url[len(QUEUE) :]
        if method == "POST":
            if not isinstance(body, dict) or "num_images" not in body:
                raise HttpError(422, "the stand-in makes pictures and nothing else")
            with self._lock:
                self._count += 1
                ticket = f"standin-{self._count}"
                when = self.clock.monotonic() + self.wait_seconds
                self._ready[ticket] = (when, next(self._pictures))
                self.asked.append(dict(body))
            at = f"{QUEUE}/standin/requests/{ticket}"
            taken = {
                "request_id": ticket,
                "status": "IN_QUEUE",
                "response_url": at,
                "status_url": f"{at}/status",
                "cancel_url": f"{at}/cancel",
            }
            return 200, {}, taken
        ticket = path.split("/requests/", 1)[-1].split("/", 1)[0]
        with self._lock:
            found = self._ready.get(ticket)
        if found is None:
            raise HttpError(404, "no such request")
        when, picture = found
        if path.endswith("/cancel"):
            with self._lock:
                self._ready.pop(ticket, None)
            return 200, {}, {"status": "CANCELLATION_REQUESTED"}
        if path.endswith("/status"):
            done = self.clock.monotonic() >= when
            return 200, {}, {"status": DONE if done else "IN_PROGRESS"}
        made = {
            "images": [{"url": picture, "content_type": "image/jpeg"}],
            "has_nsfw_concepts": [False],
        }
        return 200, {}, made
