"""Who is signed in to the app, and how they proved it.

Three ways in, none of which is a password:

- **A device.** The app makes a long random secret the first time it runs and keeps it in
  the phone's keychain. Showing it is how that install proves it is the same install.
- **Telegram.** Inside Telegram the Mini App is handed data signed with the bot's own
  token. Checking the signature proves which Telegram user opened it.
- **A code.** A code given by the bot in a player's own Telegram chat, typed into the app,
  joins the app's account to that Telegram account.

A session token is random, is sent once, and is kept here only as its hash.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from urllib.parse import parse_qsl

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

SESSION_DAYS = 30
CODE_MINUTES = 10
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # none that are mistaken for another
MIN_INSTALL = 32  # characters of secret a device must show
TELEGRAM_MAX_AGE = 86_400.0


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Newcomers:
    """How many new players one address has made in the last day.

    Nothing proves that an install of the app is one phone and not a script, so this
    holds how fast one connection can make new accounts. It is kept in memory only, and
    an address is kept only as a hash salted afresh each time the game starts: no
    address is written anywhere, and nothing here outlives the process."""

    def __init__(self, clock: Clock, most: int) -> None:
        self.clock = clock
        self.most = max(0, most)
        self.salt = secrets.token_bytes(16)
        self.seen: dict[str, list[float]] = {}

    def _name(self, address: str) -> str:
        # A home on IPv6 has a whole range of addresses: its first half names the home.
        if ":" in address:
            address = ":".join(address.split(":")[:4])
        return hashlib.sha256(self.salt + address.encode("utf-8", "replace")).hexdigest()[:24]

    def allow(self, address: str) -> bool:
        """Count one new player from this address. False when it has made its day's worth."""
        if not self.most or not address:
            return True
        now = self.clock.now()
        since = now - 86_400.0
        if len(self.seen) > 50_000:  # never more than a day's worth of a busy day
            self.seen = {k: v for k, v in self.seen.items() if v and v[-1] > since}
        name = self._name(address)
        recent = [at for at in self.seen.get(name, []) if at > since]
        if len(recent) >= self.most:
            self.seen[name] = recent
            return False
        recent.append(now)
        self.seen[name] = recent
        return True


def device_id(install: str) -> str | None:
    """The name a device is known by here: a hash of its secret, never the secret."""
    install = install.strip()
    if len(install) < MIN_INSTALL or len(install) > 256 or not install.isascii():
        return None
    return "dev_" + _hash("paracosm-device:" + install)[:32]


def telegram_user(init_data: str, bot_token: str, now: float) -> dict[str, object] | None:
    """The Telegram user who opened the Mini App, if the data it was handed is really
    Telegram's and is fresh. The check is the one Telegram documents for Mini Apps: a key
    made from the bot's token signs every field but the signature itself."""
    if not bot_token or not init_data or len(init_data) > 8192:
        return None
    fields = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    given = fields.pop("hash", "")
    if not given:
        return None
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    wanted = hmac.new(key, check.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(wanted, given):
        return None
    try:
        age = now - float(fields.get("auth_date", "0"))
        user = json.loads(fields.get("user", ""))
    except ValueError:
        return None
    if not 0 <= age <= TELEGRAM_MAX_AGE or not isinstance(user, dict) or "id" not in user:
        return None
    return user


@dataclass(frozen=True)
class Session:
    player_id: str
    platform: str
    external_id: str
    expires_at: float


class Sessions:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def issue(self, player_id: str, platform: str, external_id: str) -> tuple[str, float]:
        """A new token for a player who has just proved who they are."""
        token = secrets.token_urlsafe(32)
        now = self.clock.now()
        expires = now + SESSION_DAYS * 86_400.0
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT INTO sessions (token_hash, player_id, platform, external_id, "
                "created_at, expires_at, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_hash(token), player_id, platform, str(external_id), now, expires, now),
            )
        return token, expires

    def find(self, token: str) -> Session | None:
        if not token or len(token) > 128:
            return None
        row = self.db.query_one("SELECT * FROM sessions WHERE token_hash = ?", (_hash(token),))
        now = self.clock.now()
        if row is None or float(row["expires_at"]) < now:
            return None
        if now - float(row["last_seen"]) > 3600:
            with self.db.tx() as conn:
                conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?",
                             (now, row["token_hash"]))  # fmt: skip
        return Session(str(row["player_id"]), str(row["platform"]), str(row["external_id"]),
                       float(row["expires_at"]))  # fmt: skip

    def end(self, token: str) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))

    def end_all(self, player_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE player_id = ?", (player_id,))

    def move(self, from_player: str, to_player: str) -> None:
        """An account was joined to another: its sessions are the other's now."""
        with self.db.tx() as conn:
            conn.execute("UPDATE sessions SET player_id = ? WHERE player_id = ?",
                         (to_player, from_player))  # fmt: skip

    # -- codes that join two accounts ------------------------------------------------------------

    def link_code(self, player_id: str) -> str:
        """A short code, good once and for a few minutes, that stands for this account."""
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute("DELETE FROM link_codes WHERE player_id = ? OR expires_at < ?",
                         (player_id, now))  # fmt: skip
            conn.execute(
                "INSERT INTO link_codes (code_hash, player_id, created_at, expires_at) "
                "VALUES (?, ?, ?, ?)",
                (_hash(code), player_id, now, now + CODE_MINUTES * 60.0),
            )
        return f"{code[:4]}-{code[4:]}"

    def redeem(self, code: str) -> str | None:
        """The account a code stands for. A code is good once."""
        plain = "".join(ch for ch in code.upper() if ch.isalnum())
        if len(plain) != 8:
            return None
        now = self.clock.now()
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT player_id FROM link_codes WHERE code_hash = ? AND used_at IS NULL "
                "AND expires_at >= ?",
                (_hash(plain), now),
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE link_codes SET used_at = ? WHERE code_hash = ?",
                         (now, _hash(plain)))  # fmt: skip
            return str(row["player_id"])
