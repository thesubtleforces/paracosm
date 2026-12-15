"""``paracosm report``: how the game is doing on this machine, in a form safe to paste.

The game is built somewhere that cannot reach the real Telegram. This report is how what
happens on a real server gets back to whoever is building it: the settings Telegram reports
for the bot, what the doctor found, how many turns were played and how fast, what went
wrong and how often, and what it cost.

It holds no key, no id of a person or a chat, no bot name, and none of anyone's words:
only counts, timings, model names and the names of errors.
"""

from __future__ import annotations

import platform
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from paracosm import __version__
from paracosm.admin import doctor as doctoring
from paracosm.app import Services
from paracosm.game.worlds import WorldLibrary
from paracosm.paths import code_version

WEEK_SECONDS = 7 * 86_400.0
RECENT = 5000
COUNTED = (
    "story.started", "story.ended", "story.continued", "turn.delivered", "turn.failed",
    "turn.fallback", "turn.invalid_output", "turn.over_budget", "turn.refused",
    "turn.stale_button", "turn.truncated", "access.denied", "access.waitlisted",
    "table.hosted", "table.joined", "feedback.rating", "feedback.note", "report.turn",
    "safety.hardline", "safety.crisis", "safety.minor", "allowance.reached", "alarm.raised",
    "purchase.completed", "purchase.refused", "purchase.refunded", "subscription.renewed",
    "ops.started", "ops.recovered_turn", "media.shown", "media.failed", "media.refused",
)  # fmt: skip
BOT_FLAGS = (
    "can_join_groups", "can_read_all_group_messages", "supports_inline_queries",
    "has_topics_enabled", "has_main_web_app", "can_connect_to_business",
)  # fmt: skip
SAFE_DETAIL = ("Telegram",)  # errors whose own words come from a service, never from a player

# A second line of defence. Nothing below is meant to put a key, an id or a name into the
# report; whatever does anyway (a path, a service's own error words) is struck out here.
SCRUB = (
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}"), "[token]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"), "[key]"),
    (re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}"), "@[name]"),
    (re.compile(r"(/home|/Users)/[^/\s]+"), r"\1/[user]"),
    (re.compile(r"(?<![\w.$])-?\d{7,}(?![\w.])"), "[id]"),
)


def scrub(text: str) -> str:
    for pattern, instead in SCRUB:
        text = pattern.sub(instead, text)
    return text


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def _top(counter: Counter[Any], limit: int = 8) -> Iterable[tuple[Any, int]]:
    return counter.most_common(limit)


def build_report(
    svc: Services,
    library: WorldLibrary | None = None,
    *,
    bot_call: Callable[[str, dict[str, Any] | None], Any] | None = None,
    routes: dict[str, Any] | None = None,
    newer: str = "",
) -> str:
    """``newer``: one sentence, when a newer version of the game has been pushed than this
    machine has. Whoever reads the report needs to know it is of an older copy."""
    now = svc.clock.now()
    since = now - WEEK_SECONDS
    out: list[str] = [
        "Paracosm report, " + datetime.fromtimestamp(now, tz=UTC).strftime("%d %b %Y %H:%M UTC"),
        "(No keys, no ids, no names and none of anyone's words: counts, timings and errors.)",
        "",
        f"engine {__version__}, schema {svc.db.schema_version()}, "
        f"python {sys.version.split()[0]}, {platform.system()} {platform.release()} "
        f"{platform.machine()}",
        f"code {code_version()[:7] or 'version not written down (a working copy)'}",
        f"env {svc.config.env}, doors {svc.config.access_mode}, {svc.config.workers} workers",
    ]
    if newer:
        out.insert(len(out) - 1, f"NOT THE NEWEST: {newer}")
    on = sorted(name for name, value in svc.switches.all().items() if value)
    out.append("switches on: " + (", ".join(on) if on else "none"))

    out.extend(["", "The bot, as Telegram reports it"])
    if bot_call is None:
        out.append("  not asked (no bot token here)")
    else:
        try:
            me = dict(bot_call("getMe", None))
            hook = dict(bot_call("getWebhookInfo", None))
            flags = ", ".join(f"{flag}={me[flag]}" for flag in BOT_FLAGS if flag in me)
            out.append(f"  {flags}")
            out.append(
                f"  webhook {'SET' if hook.get('url') else 'none'}; "
                f"updates waiting {hook.get('pending_update_count', '?')}; "
                f"last delivery error: {hook.get('last_error_message') or 'none'}"
            )
        except Exception as exc:  # a report reports; it does not fall over
            out.append(f"  could not be asked: {type(exc).__name__}")

    out.extend(["", "The doctor"])
    checks = doctoring.Doctor(svc, library, bot_call=bot_call, routes=routes).run()
    for check in checks:
        if check.status != doctoring.PASS:
            out.append(f"  {check.status}  {check.name}: {check.detail}")
    passed = sum(1 for c in checks if c.status == doctoring.PASS)
    out.append(f"  {passed} of {len(checks)} checks pass")

    out.extend(["", "What happened (last 7 days / ever)"])
    for name in COUNTED:
        ever = svc.events.count(name)
        if ever:
            out.append(f"  {name:<24} {svc.events.count(name, since=since):>6} / {ever}")

    delivered = [
        float(e["props"]["ms"]) / 1000.0
        for e in svc.events.recent("turn.delivered", limit=RECENT)
        if e["ts"] >= since and "ms" in e["props"]
    ]
    out.extend(["", "From a move to its reply (last 7 days)"])
    if delivered:
        out.append(
            f"  {len(delivered)} replies: half within {_percentile(delivered, 0.5):.1f}s, "
            f"95% within {_percentile(delivered, 0.95):.1f}s, slowest {max(delivered):.1f}s"
        )
    else:
        out.append("  none yet")

    failed: Counter[tuple[str, str]] = Counter()
    said: Counter[str] = Counter()
    for event in svc.events.recent("turn.failed", limit=RECENT):
        props = event["props"]
        error = str(props.get("error", "?"))
        failed[(str(props.get("step", "turn")), error)] += 1
        if error.startswith(SAFE_DETAIL) and props.get("detail"):
            said[str(props["detail"])[:140]] += 1
    bad: Counter[tuple[str, str, str]] = Counter()
    for event in svc.events.recent("turn.invalid_output", limit=RECENT):
        props = event["props"]
        bad[(str(props.get("role", "?")), str(props.get("why", "?"))[:60],
             str(props.get("model", "")))] += 1  # fmt: skip
    fell: Counter[tuple[str, str, str]] = Counter()
    for event in svc.events.recent("turn.fallback", limit=RECENT):
        props = event["props"]
        fell[(str(props.get("role", "?")), str(props.get("why", "?"))[:60],
              str(props.get("model", "")))] += 1  # fmt: skip
    slow: Counter[str] = Counter(
        str(e["props"].get("why") or e["props"].get("where") or "?")[:80]
        for e in svc.events.recent("turn.over_budget", limit=RECENT)
    )
    out.extend(["", "What went wrong (ever, most frequent first)"])
    if not (failed or bad or fell or slow):
        out.append("  nothing")
    for (step, error), n in _top(failed):
        out.append(f"  turn failed at {step}: {error} x{n}")
    for words, n in _top(said, 6):
        out.append(f"    Telegram said: {words} x{n}")
    for (role, why, model), n in _top(bad):
        out.append(f"  {role} output rejected ({why}) {model} x{n}")
    for (role, why, model), n in _top(fell):
        out.append(f"  {role} fell back ({why}) {model} x{n}")
    for why, n in _top(slow, 6):
        out.append(f"  asked to try again ({why}) x{n}")

    out.extend(["", "Models (ever)"])
    rows = svc.db.query(
        "SELECT role, model, COUNT(*) AS calls, SUM(ok) AS good, AVG(latency_ms) AS ms, "
        "SUM(cost_usd) AS usd FROM usage_ledger WHERE kind = 'llm' "
        "GROUP BY role, model ORDER BY calls DESC LIMIT 14"
    )
    for row in rows:
        ms = f"{float(row['ms']):.0f} ms" if row["ms"] is not None else "-"
        out.append(
            f"  {str(row['role'] or '-'):<10} {str(row['model'] or '-'):<38} "
            f"{int(row['calls']):>5} calls, {int(row['good'] or 0)} ok, {ms}, "
            f"${float(row['usd'] or 0):.4f}"
        )
    if not rows:
        out.append("  no calls yet")

    out.extend(["", "Spending"])
    for line in svc.ledger.lines():
        if line.used > 0 or line.name in ("pilot", "free_play"):
            limit = "no limit" if line.limit is None else f"of ${line.limit:.2f}"
            out.append(f"  {line.name:<16} ${line.used:.4f} {limit}")

    # Scenes to step into: what became of the newest, a line each, and the day's count
    # beside the vendor's. Each line is made of fixed words, a time, a count and the
    # vendor's own short code: nobody's name, id or words.
    from paracosm.media.walk import last_audit, recent

    scenes = recent(svc.db, 8)
    counted = last_audit(svc.db)
    if scenes or counted:
        out.extend(["", "Scenes (newest first)"])
        out.extend(f"  {line}" for line in scenes)
        if counted:
            drift = counted.get("drift") or []
            out.append(
                f"  the vendor's count beside the game's, for {counted.get('day')}: "
                + (f"the vendor counted more ({', '.join(map(str, drift))})"
                   + (", and the maker has looked" if counted.get("seen") else "")
                   if drift else "they agreed")
            )  # fmt: skip

    paid = svc.db.query(
        "SELECT kind, COUNT(*) AS n, SUM(refunded_at IS NOT NULL) AS back FROM payments "
        "GROUP BY kind ORDER BY kind"
    )
    if paid:
        out.extend(["", "Payments (kinds only)"])
        for row in paid:
            out.append(
                f"  {row['kind']:<10} {int(row['n'])}, of which refunded {int(row['back'] or 0)}"
            )
    from paracosm.telegram.paytest import report_lines

    money = report_lines(svc)
    if money:
        out.extend(["", *money])
    return scrub("\n".join(out))
