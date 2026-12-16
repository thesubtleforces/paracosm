"""Internal ids.

Every player, table, campaign and turn has an id made here. Ids are random, carry no
personal data, and are the only thing ever used to build a path, so a stranger's text can
never choose where the engine reads or writes.
"""

from __future__ import annotations

import re
import secrets

_PREFIX_RE = re.compile(r"[a-z]{2}")
_ID_RE = re.compile(r"[a-z]{2}_[0-9a-f]{16}")

PLAYER = "pl"
TABLE = "tb"
CAMPAIGN = "cp"
TURN = "tn"
GRANT = "gr"
JOB = "jb"
ORDER = "or"
DESK = "dk"
WALK = "wk"


def new_id(prefix: str) -> str:
    if not _PREFIX_RE.fullmatch(prefix):
        raise ValueError(f"bad id prefix: {prefix!r}")
    return f"{prefix}_{secrets.token_hex(8)}"


def is_id(value: object, prefix: str | None = None) -> bool:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        return False
    return prefix is None or value.startswith(prefix + "_")


def require_id(value: object, prefix: str) -> str:
    if not is_id(value, prefix):
        raise ValueError(f"not a valid {prefix} id")
    assert isinstance(value, str)
    return value
