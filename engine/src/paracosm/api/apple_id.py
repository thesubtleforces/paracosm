"""Sign in with Apple: checking the token Apple gives the app.

The app asks Apple who is using it. Apple answers with a signed token that names an
account by a number of Apple's own making, the same every time for this app and for no
other. The game checks the signature against the keys Apple publishes and reads that
number. Nothing else is asked for or kept: no name, no email.

This is verification only. The game holds no secret to do it, and there is no library:
an RS256 signature is one modular power and one comparison, which Python does itself.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any

from paracosm.clock import Clock
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_json

ISSUER = "https://appleid.apple.com"
KEYS_URL = "https://appleid.apple.com/auth/keys"
PLATFORM = "appleid"  # the identity: Apple's own number for this person, in this app
MAX_TOKEN = 4096
LEEWAY_SECONDS = 60.0
KEYS_FOR_SECONDS = 86_400.0  # Apple changes its keys rarely
ASK_AGAIN_AFTER = 60.0  # an unknown key is a reason to ask again, but not on every request
MIN_KEY_BYTES = 256  # 2048 bits: nothing weaker is believed
# What comes before a SHA-256 hash inside an RSA signature (PKCS #1 v1.5, RFC 8017 9.2).
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")

Http = Callable[..., tuple[int, dict[str, str], Any]]


def _unpad(text: str) -> bytes | None:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, binascii.Error):
        return None


def _json(text: str) -> dict[str, Any] | None:
    raw = _unpad(text)
    if raw is None:
        return None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def signature_holds(message: bytes, signature: bytes, modulus: int, exponent: int) -> bool:
    """Whether ``signature`` is an RS256 signature of ``message`` under a public key."""
    size = (modulus.bit_length() + 7) // 8
    if size < MIN_KEY_BYTES or len(signature) != size or exponent < 3:
        return False
    number = int.from_bytes(signature, "big")
    if number >= modulus:
        return False
    opened = pow(number, exponent, modulus).to_bytes(size, "big")
    digest = SHA256_PREFIX + hashlib.sha256(message).digest()
    wanted = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return hmac.compare_digest(opened, wanted)


def verify(
    token: str, keys: dict[str, tuple[int, int]], *, audience: str, now: float, nonce: str = "",
) -> str | None:  # fmt: skip
    """Apple's number for whoever this token names, or None if the token is not one of
    Apple's, is not for this app, is out of date, or was not made for this sign-in."""
    if not token or len(token) > MAX_TOKEN or token.count(".") != 2 or not audience:
        return None
    head_text, body_text, signature_text = token.split(".")
    head, body, signature = _json(head_text), _json(body_text), _unpad(signature_text)
    if head is None or body is None or signature is None:
        return None
    key = keys.get(str(head.get("kid") or ""))
    if head.get("alg") != "RS256" or key is None:
        return None  # only the one way Apple signs, and only with a key Apple published
    if not signature_holds(f"{head_text}.{body_text}".encode("ascii"), signature, *key):
        return None
    expires, made = body.get("exp"), body.get("iat")
    if not isinstance(expires, int | float) or expires <= now - LEEWAY_SECONDS:
        return None
    if isinstance(made, int | float) and made > now + LEEWAY_SECONDS:
        return None
    for_whom = body.get("aud")
    if body.get("iss") != ISSUER or for_whom != audience:
        return None
    if nonce and not hmac.compare_digest(str(body.get("nonce") or ""), nonce):
        return None  # a token made for another sign-in, shown again here
    who = body.get("sub")
    return who if isinstance(who, str) and 0 < len(who) <= 128 else None


class AppleKeys:
    """The keys Apple signs with, fetched from Apple and kept for a day."""

    def __init__(self, clock: Clock, http: Http = request_json, url: str = KEYS_URL) -> None:
        self.clock = clock
        self.http = http
        self.url = url
        self.keys: dict[str, tuple[int, int]] = {}
        self.fetched_at = float("-inf")

    def _fetch(self) -> None:
        self.fetched_at = self.clock.now()
        try:
            status, _, body = self.http("GET", self.url, timeout=10.0)
        except (HttpError, HttpTimeout, HttpUnreachable):
            return  # the keys already held are still Apple's
        found: dict[str, tuple[int, int]] = {}
        listed = body.get("keys") if status == 200 and isinstance(body, dict) else None
        for key in listed if isinstance(listed, list) else ():
            if not isinstance(key, dict) or key.get("kty") != "RSA":
                continue
            modulus, exponent = _unpad(str(key.get("n") or "")), _unpad(str(key.get("e") or ""))
            if key.get("kid") and modulus and exponent:
                found[str(key["kid"])] = (
                    int.from_bytes(modulus, "big"), int.from_bytes(exponent, "big"),
                )  # fmt: skip
        if found:
            self.keys = found

    def for_token(self, token: str) -> dict[str, tuple[int, int]]:
        """The keys to check a token against, asking Apple again if its key is not known."""
        age = self.clock.now() - self.fetched_at
        head = _json(token.split(".")[0]) if token else None
        unknown = head is not None and str(head.get("kid") or "") not in self.keys
        if age > KEYS_FOR_SECONDS or (unknown and age > ASK_AGAIN_AFTER):
            self._fetch()
        return self.keys
