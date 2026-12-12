"""A small JSON-over-HTTPS helper for the vendors the engine calls.

Errors never carry request headers, so a key cannot end up in a log line.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any

MAX_ERROR_BODY = 600


class HttpError(Exception):
    """The server answered, with a status that is not success."""

    def __init__(self, status: int, body: str, retry_after: float | None = None) -> None:
        super().__init__(f"HTTP {status}: {body[:MAX_ERROR_BODY]}")
        self.status = status
        self.body = body
        self.retry_after = retry_after

    def json(self) -> Any:
        try:
            return json.loads(self.body)
        except ValueError:
            return None


class HttpTimeout(Exception):
    """No answer came back in time. The request may have been processed."""


class HttpUnreachable(Exception):
    """The request never reached the server."""


def request_json(
    method: str,
    url: str,
    *,
    body: Any = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict[str, str], Any]:
    """Send a request and parse a JSON answer. Returns (status, headers, parsed body)."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    all_headers = {"Accept": "application/json", **(dict(headers) if headers else {})}
    if data is not None:
        all_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=all_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            status = int(response.status)
            response_headers = {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        retry = exc.headers.get("Retry-After") if exc.headers else None
        try:
            retry_after = float(retry) if retry else None
        except ValueError:
            retry_after = None
        raise HttpError(exc.code, text, retry_after) from None
    except TimeoutError:
        raise HttpTimeout(method) from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise HttpTimeout(method) from None
        raise HttpUnreachable(type(exc.reason).__name__) from None
    except (ConnectionError, OSError):
        raise HttpTimeout(method) from None
    if not raw:
        return status, response_headers, None
    try:
        return status, response_headers, json.loads(raw)
    except ValueError:
        raise HttpError(status, raw.decode("utf-8", "replace")) from None
