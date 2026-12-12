#!/usr/bin/env python3
"""The watchdog that does not live on the game's own machine.

Run it from cron on a second machine, every few minutes. It asks for the game's health
report and raises an alarm when the report says something is wrong, when it has gone
stale, or when it cannot be fetched at all. The alarm goes through whatever command you
give it, which must NOT be the game's own bot: a bot that is down cannot say so.

    */3 * * * *  monitor.py \
        --fetch "ssh game-server cat /srv/paracosm/health.json" \
        --alert "mail -s 'Paracosm needs you' you@example.org" \
        --state /var/tmp/paracosm-monitor.state

The alarm is raised once when trouble starts, again every --repeat minutes while it
lasts, and once more when the game is well again. The message arrives on the alert
command's standard input. Standard library only: nothing to install.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path


def fetch(command: str, timeout: float) -> tuple[dict | None, str]:
    """Run the fetch command. Returns the parsed report, or None and why not."""
    try:
        done = subprocess.run(
            shlex.split(command), capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"the health report could not be fetched ({type(exc).__name__})"
    if done.returncode != 0:
        return None, f"the health report could not be fetched (exit {done.returncode})"
    try:
        report = json.loads(done.stdout)
    except ValueError:
        return None, "the health report could not be read"
    return (report, "") if isinstance(report, dict) else (None, "the health report is not a report")


def judge(report: dict | None, why_not: str, now: float, max_age: float) -> list[str]:
    """What is wrong, as sentences. Empty when all is well."""
    if report is None:
        return [why_not]
    problems = [str(p) for p in report.get("problems") or []]
    if not report.get("ok") and not problems:
        problems.append("the game reports that it is not all right")
    age = now - float(report.get("at") or 0.0)
    if age > max_age:
        problems.append(f"the health report is {age / 60:.0f} minutes old: the game has stopped")
    return problems


def alert(command: str, message: str, timeout: float) -> bool:
    try:
        done = subprocess.run(
            shlex.split(command), input=message, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fetch", required=True, help="a command that prints the health report")
    parser.add_argument("--alert", required=True, help="a command that tells you; message on stdin")
    parser.add_argument("--state", required=True, type=Path, help="a file to remember trouble in")
    parser.add_argument("--max-age", type=float, default=300.0, help="seconds before a report is stale")
    parser.add_argument("--repeat", type=float, default=60.0, help="minutes between repeated alarms")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    now = time.time()
    report, why_not = fetch(args.fetch, args.timeout)
    problems = judge(report, why_not, now, args.max_age)
    try:
        state = json.loads(args.state.read_text())
    except (OSError, ValueError):
        state = {}
    since, last = state.get("since"), float(state.get("last_alert") or 0.0)

    if problems:
        due = since is None or now - last >= args.repeat * 60
        if due:
            started = "" if since is None else f" (since {time.strftime('%H:%M UTC', time.gmtime(since))})"
            sent = alert(args.alert, f"Paracosm needs you{started}:\n- " + "\n- ".join(problems) + "\n", args.timeout)
            last = now if sent else last
        args.state.write_text(json.dumps({"since": since or now, "last_alert": last}))
        return 1
    if since is not None:
        minutes = (now - float(since)) / 60
        alert(args.alert, f"Paracosm is well again, after {minutes:.0f} minutes.\n", args.timeout)
    args.state.write_text(json.dumps({}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
