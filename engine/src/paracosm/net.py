"""A small JSON-over-HTTPS helper for the vendors the engine calls.

Errors never carry request headers, so a key cannot end up in a log line.
"""

from __future__ import annotations

import http.client
import json
import socket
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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A file is fetched from where it was said to be, and from nowhere it points on to."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def fetch_bytes(url: str, *, max_bytes: int, timeout: float = 20.0) -> tuple[bytes, str]:
    """Fetch one file over https, following no redirect. Returns its bytes and the kind
    of file it says it is. Anything larger than ``max_bytes`` is an error, not a longer
    wait."""
    if not url.startswith("https://"):
        raise HttpUnreachable("not an https address")
    request = urllib.request.Request(url, method="GET")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            kind = str(response.headers.get("Content-Type") or "")
            data = response.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        raise HttpError(exc.code, "") from None
    except TimeoutError:
        raise HttpTimeout("GET") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise HttpTimeout("GET") from None
        raise HttpUnreachable(type(exc.reason).__name__) from None
    except (ConnectionError, OSError):
        raise HttpTimeout("GET") from None
    if len(data) > max_bytes:
        raise HttpError(413, "larger than is kept here")
    return data, kind.split(";")[0].strip().lower()


def request_raw(
    method: str,
    url: str,
    *,
    data: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 20.0,
    max_bytes: int = 4 * 1024 * 1024,
) -> tuple[int, dict[str, str], bytes]:
    """Send bytes and get bytes back, following no redirect: for a file put where a
    vendor said to put it, and for an answer that is not JSON. Returns (status, headers,
    body). Anything larger than ``max_bytes`` is an error, not a longer wait."""
    if not url.startswith("https://"):
        raise HttpUnreachable("not an https address")
    request = urllib.request.Request(url, data=data, headers=dict(headers or {}), method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(max_bytes + 1)
            status = int(response.status)
            response_headers = {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        text = exc.read(MAX_ERROR_BODY * 4).decode("utf-8", "replace")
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
    if len(body) > max_bytes:
        raise HttpError(413, "larger than is read here")
    return status, response_headers, body


# -- this machine's own ports ----------------------------------------------------------------


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    """Whether a program could begin listening on this port of this machine now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def local_health(port: int, timeout: float = 2.0) -> Any:
    """What answers ``/v1/health`` on a port of this machine, or None. It is asked
    straight, never through a proxy the environment names."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/v1/health", headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return None
        return json.loads(response.read(65_536).decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def port_state(port: int) -> str:
    """Who holds a port of this machine: "free" (nobody), "game" (this game answers on
    it) or "other" (some other program). The game listens on one port for its site and
    its app, and a port another program holds cannot be shared."""
    if port_free(port):
        return "free"
    health = local_health(port)
    is_game = isinstance(health, dict) and health.get("ok") is True and "version" in health
    return "game" if is_game else "other"
