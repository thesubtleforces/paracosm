"""One answer to "is the game all right?", for the watchdog outside this machine.

``paracosm health`` prints it and exits 0 or 1. The running bot also writes it to
``health.json`` in the data folder once a minute, and can touch a dead man's switch (a URL
that raises an alarm when it stops being called), so that a monitor on another machine
needs nothing from this one but silence to know that something is wrong.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from paracosm.admin.watchdog import STALE_AFTER_SECONDS, heartbeat_age
from paracosm.app import Services

HEALTH_FILE = "health.json"
WAITING_TOO_LONG = 300.0  # an update received this long ago and still not answered
JOB_OVERDUE = 600.0


def check_health(svc: Services, *, expect_running: bool = True) -> dict[str, Any]:
    """Look at the signs of life. ``problems`` is empty when all is well."""
    now = svc.clock.now()
    problems: list[str] = []
    age = heartbeat_age(svc.db, svc.clock)
    if expect_running and (age is None or age > STALE_AFTER_SECONDS):
        problems.append(
            "the bot has never polled" if age is None
            else f"the bot last polled {age:.0f} seconds ago"
        )  # fmt: skip
    row = svc.db.query_one(
        "SELECT COUNT(*) AS n, MIN(received_at) AS oldest FROM inbox WHERE done_at IS NULL"
    )
    waiting = int(row["n"]) if row else 0
    oldest = now - float(row["oldest"]) if row and row["oldest"] is not None else 0.0
    if waiting and oldest > WAITING_TOO_LONG:
        problems.append(f"{waiting} messages have waited up to {oldest:.0f} seconds for an answer")
    overdue = int(
        svc.db.scalar(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'running') AND run_at < ?",
            (now - JOB_OVERDUE,),
        )
        or 0
    )
    if overdue:
        problems.append(f"{overdue} background jobs are overdue")
    failures = svc.events.count("turn.failed", since=now - 600)
    if failures >= 10:
        problems.append(f"{failures} turns failed in the last ten minutes")
    switches = {name: value for name, value in svc.switches.all().items() if value}
    return {
        "ok": not problems,
        "at": now,
        "heartbeat_age": age,
        "waiting": waiting,
        "oldest_waiting": round(oldest, 1),
        "jobs_overdue": overdue,
        "turn_failures_10m": failures,
        "switches_on": sorted(switches),
        "problems": problems,
    }


def write_health(svc: Services, report: dict[str, Any] | None = None) -> Path:
    """Write the report beside the data, whole or not at all."""
    report = report if report is not None else check_health(svc)
    path = Path(svc.config.home) / HEALTH_FILE
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(report, sort_keys=True))
    partial.replace(path)
    return path


def beat(svc: Services, timeout: float = 8.0) -> bool:
    """Write the health file, and touch the dead man's switch if all is well.

    The switch is a plain web address from the config (``[ops] heartbeat_url``). Nothing
    about the game or its players is sent to it: only the fact of the call.
    """
    report = check_health(svc)
    write_health(svc, report)
    url = str(svc.config.section("ops").get("heartbeat_url") or "").strip()
    if not url or not report["ok"]:
        return False
    if not url.startswith("https://"):
        return False
    try:
        request = urllib.request.Request(url, method="GET", headers={"User-Agent": "heartbeat"})
        with urllib.request.urlopen(request, timeout=timeout):
            return True
    except (urllib.error.URLError, TimeoutError, OSError):
        return False
