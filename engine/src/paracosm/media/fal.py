"""fal.ai's queue: ask for a picture, a clip or a voice, wait for it, fetch it.

One request is three steps. The work is submitted and gets an id; its status is asked for
until it is done; then the result is fetched. Nothing here knows what a picture is for:
it is handed an endpoint and what to send, and gives back what the vendor answered.

Every way this can go wrong ends in one of two errors, so that the caller has one decision
to make: ``MediaRefused`` (the vendor will not make this, and asking again will not help)
or ``MediaUnavailable`` (not now: the scene goes without).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_json

QUEUE = "https://queue.fal.run"
KEY_ENV = "FAL_KEY"
DONE, FAILED = "COMPLETED", ("FAILED", "ERROR", "CANCELLED", "CANCELED")
REFUSED_STATUSES = (400, 401, 403, 404, 422)  # asking again in the same words changes nothing
Http = Callable[..., tuple[int, dict[str, str], Any]]


class MediaError(Exception):
    """Something could not be made."""


class MediaRefused(MediaError):
    """The vendor will not make this: a bad key, a bad request, or its safety checker."""


class MediaUnavailable(MediaError):
    """Not now: the vendor is slow, down or unreachable."""


class Fal:
    def __init__(
        self,
        key: str,
        *,
        http: Http = request_json,
        clock: Clock | None = None,
        queue: str = QUEUE,
    ) -> None:
        if not key:
            raise ValueError("a fal key is required")
        self._headers = {"Authorization": f"Key {key}"}
        self.http = http
        self.clock = clock or SystemClock()
        self.queue = queue.rstrip("/")

    def _ask(self, method: str, url: str, *, body: Any = None, timeout: float = 20.0,
             headers: Mapping[str, str] | None = None) -> Any:  # fmt: skip
        try:
            _, _, answer = self.http(
                method, url, body=body, headers={**self._headers, **(headers or {})},
                timeout=timeout,
            )  # fmt: skip
        except HttpError as exc:
            words = str(exc)[:200]
            if exc.status in REFUSED_STATUSES:
                raise MediaRefused(f"{exc.status}: {words}") from None
            raise MediaUnavailable(f"{exc.status}: {words}") from None
        except (HttpTimeout, HttpUnreachable) as exc:
            raise MediaUnavailable(type(exc).__name__) from None
        if not isinstance(answer, dict):
            raise MediaUnavailable("an answer that is not an object")
        return answer

    def run(
        self,
        endpoint: str,
        payload: Mapping[str, Any],
        *,
        wait_seconds: float = 45.0,
        expire_seconds: int = 86_400,
        low_priority: bool = False,
    ) -> dict[str, Any]:
        """Make one thing and return the vendor's result. Blocks for at most
        ``wait_seconds``; work still unfinished then is cancelled and not paid for twice."""
        deadline = self.clock.monotonic() + wait_seconds
        headers = {
            # The vendor deletes what it made after this long: nothing of a player's is
            # left on its servers once the picture has been shown.
            "X-Fal-Object-Lifecycle-Preference": json.dumps(
                {"expiration_duration_seconds": int(expire_seconds)}
            ),
            # And it keeps no copy of what was asked or answered. Left unsaid, the vendor
            # keeps both for 90 days, for a history page nobody here reads.
            "X-Fal-Store-IO": "0",
            "X-Fal-Queue-Priority": "low" if low_priority else "normal",
        }
        ticket = self._ask(
            "POST", f"{self.queue}/{endpoint.strip('/')}", body=dict(payload), headers=headers
        )
        status_url, result_url = ticket.get("status_url"), ticket.get("response_url")
        if not (isinstance(status_url, str) and isinstance(result_url, str)):
            raise MediaUnavailable("the queue gave no ticket")
        pause = 0.4
        status = str(ticket.get("status", ""))
        while status != DONE:
            if status in FAILED:
                raise MediaRefused(f"the work ended as {status}")
            if self.clock.monotonic() >= deadline:
                self._cancel(ticket.get("cancel_url"))
                raise MediaUnavailable(f"not made within {wait_seconds:.0f} seconds")
            self.clock.sleep(pause)
            pause = min(pause * 1.6, 3.0)
            status = str(self._ask("GET", status_url).get("status", ""))
        result = self._ask("GET", result_url, timeout=30.0)
        if "detail" in result and len(result) == 1:
            # How the vendor reports work that was accepted and then would not run.
            raise MediaRefused(str(result["detail"])[:200])
        return result

    def _cancel(self, url: Any) -> None:
        if not isinstance(url, str):
            return
        try:
            self._ask("PUT", url, timeout=8.0)
        except MediaError:
            pass  # it finishes or it does not: either way nobody is waiting for it
