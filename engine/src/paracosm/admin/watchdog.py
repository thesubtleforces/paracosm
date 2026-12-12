"""Tell systemd the game is alive, but only while it really is.

The unit file sets ``WatchdogSec``. systemd restarts the process if it stops hearing from
it. The ping is sent only while the loop that talks to players has run recently, so a
process that is up but stuck is restarted too.
"""

from __future__ import annotations

import os
import socket

from paracosm.clock import Clock
from paracosm.store.db import MainDB

HEARTBEAT_KEY = "telegram:last_poll"
STALE_AFTER_SECONDS = 120.0
FUTURE_TOLERANCE_SECONDS = 5.0


def sd_notify(message: str) -> bool:
    """Send one message to systemd's notification socket. False where there is none."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return False
    if address.startswith("@"):
        address = "\0" + address[1:]  # an abstract socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(message.encode())
    except OSError:
        return False
    return True


def heartbeat_age(db: MainDB, clock: Clock) -> float | None:
    """Seconds since the game last asked the platform for updates, or None if never."""
    value = db.kv_get(HEARTBEAT_KEY)
    try:
        age = None if value is None else clock.now() - float(value)
    except ValueError:
        return None
    if age is None or age < -FUTURE_TOLERANCE_SECONDS:
        # A heartbeat stamped in the future is not a sign of life. A live loop overwrites
        # it within seconds; only a stuck one leaves it standing after the clock was set back.
        return None
    return max(0.0, age)


def ping_if_alive(db: MainDB, clock: Clock) -> bool:
    age = heartbeat_age(db, clock)
    if age is None or age > STALE_AFTER_SECONDS:
        return False
    return sd_notify("WATCHDOG=1")
