"""Deleting what the privacy policy says is deleted.

- Operational records (turn timings, errors, alarms): 30 days.
- Funnel events ("a story started"), under a random id: 13 months.
- Finished background jobs: 30 days.
- Backups kept on this machine: 30 days.
- The face of a hero that no player's record names any more: at the next pass. (It goes
  with its hero when they are let go. This takes away one that a stop of the game, at the
  wrong instant, left behind.)

Stories, accounts and the cost ledger are not touched here. A story goes when its player
deletes it; the ledger stays, under ids that point at nobody once an account is gone.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from paracosm.admin.backup import prune_backups
from paracosm.clock import Clock
from paracosm.store import mediastore
from paracosm.store.db import MainDB

DAY = 86_400.0
OPERATIONAL_DAYS = 30
FUNNEL_DAYS = 396  # thirteen months
JOB_DAYS = 30
MEDIA_DAYS = 30
PUSH_UNSEEN_DAYS = 180
FACE_LEFT_SECONDS = 3600.0
# Event names that are operational records, by their first word.
OPERATIONAL = ("turn.", "ops.", "alarm.", "budget.", "media.", "push.")


@dataclass
class Swept:
    operational: int = 0
    funnel: int = 0
    jobs: int = 0
    backups: int = 0
    media: int = 0
    faces: int = 0

    def total(self) -> int:
        return self.operational + self.funnel + self.jobs + self.backups + self.media + self.faces


def _is_operational_sql() -> str:
    return " OR ".join(f"name LIKE '{prefix}%'" for prefix in OPERATIONAL)


def sweep(
    db: MainDB, clock: Clock, backup_dir: Path | None = None, home: Path | None = None
) -> Swept:
    """One retention pass. Safe to run as often as you like."""
    now = clock.now()
    out = Swept()
    ops_cutoff = now - OPERATIONAL_DAYS * DAY
    funnel_cutoff = now - FUNNEL_DAYS * DAY
    operational = _is_operational_sql()
    with db.tx() as conn:
        # The door in the append-only rule: nothing newer than this cutoff can be deleted,
        # whatever the statements below ask for.
        conn.execute("DELETE FROM retention_pass")
        conn.execute("INSERT INTO retention_pass (cutoff) VALUES (?)", (ops_cutoff,))
        out.operational = conn.execute(
            f"DELETE FROM events WHERE ts < ? AND ({operational})", (ops_cutoff,)
        ).rowcount
        out.funnel = conn.execute(
            f"DELETE FROM events WHERE ts < ? AND NOT ({operational})", (funnel_cutoff,)
        ).rowcount
        conn.execute("DELETE FROM retention_pass")
        out.jobs = conn.execute(
            "DELETE FROM jobs WHERE status IN ('done', 'failed') AND updated_at < ?",
            (now - JOB_DAYS * DAY,),
        ).rowcount
        # Long after the vendor has deleted the files themselves.
        out.media = conn.execute(
            "DELETE FROM media WHERE created_at < ?", (now - MEDIA_DAYS * DAY,)
        ).rowcount
        # A store's notice is sent again for an hour or so, never after months.
        conn.execute("DELETE FROM store_notices WHERE received_at < ?", (now - MEDIA_DAYS * DAY,))
        # What the push service said of a send is of no use after a day; an address no
        # app has confirmed for half a year belongs to a phone that is gone.
        conn.execute("DELETE FROM push_tickets WHERE sent_at < ?", (now - DAY,))
        conn.execute(
            "DELETE FROM push_addresses WHERE seen_at < ?", (now - PUSH_UNSEEN_DAYS * DAY,)
        )
    if backup_dir is not None:
        out.backups = len(prune_backups(backup_dir, clock))
    if home is not None:
        # A face is written down the moment after it is kept: one that has lain for an
        # hour with no record naming it is nobody's.
        named = [str(row["face"]) for row in db.query("SELECT face FROM heroes")]
        out.faces = mediastore.sweep_faces(home, named, now - FACE_LEFT_SECONDS)
    return out
