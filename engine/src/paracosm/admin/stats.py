"""The numbers the launch is steered by.

Counts, shares and timings, worked out from the game's own event log and ledgers. No
names, no ids and none of anyone's words: the same figures go to the maker's chat each
morning, to a terminal, and (as JSON) to whatever reads them next.

A start link's label is shown only if the maker registered it with ``paracosm link``.
Anything else that came after ``/start`` is a word a stranger chose, and is counted
under "other" without being repeated.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from paracosm.app import Services
from paracosm.community.passport import SHARE_PREFIX
from paracosm.safety.invites import PREFIX as INVITE_PREFIX

DAY = 86_400.0
LINKS_KEY = "links:labels"  # the labels the maker has made start links for
DIGEST_KEY = "digest:last_day"
MAX_LABELS = 200
SAMPLE = 20_000  # at most this many timings are read for the percentiles

# The numbers the launch waits on (docs/launch, and the plan's gates). Each is a share.
GATES = (
    ("stories that reach an ending", "ending_rate", 0.60),
    ("new players back on three separate days", "returned_rate", 0.15),
)


# -- the labels the maker made -----------------------------------------------------------------


def labels(svc: Services) -> list[str]:
    try:
        found = json.loads(svc.db.kv_get(LINKS_KEY) or "[]")
    except ValueError:
        return []
    return [str(label) for label in found if isinstance(label, str)]


def add_label(svc: Services, label: str) -> bool:
    """Remember a label for a start link. False if it cannot be one."""
    label = label.strip()
    reserved = label.startswith((SHARE_PREFIX, INVITE_PREFIX))
    if not label or len(label) > 32 or reserved or not _plain(label):
        return False
    known = labels(svc)
    if label not in known:
        svc.db.kv_set(LINKS_KEY, json.dumps([*known, label][-MAX_LABELS:]))
    return True


def _plain(label: str) -> bool:
    return all(ch.isascii() and (ch.isalnum() or ch in "-_") for ch in label)


def source_name(source: str | None, known: set[str], worlds: set[str]) -> str:
    """Where a player came from, as one of a small number of fixed names."""
    if not source:
        return "no link"
    if source.startswith(SHARE_PREFIX):
        return "a friend's card"
    if source.startswith(INVITE_PREFIX):
        return "an invitation"
    if source in worlds:
        return "a link to a story"
    return f"link: {source}" if source in known else "other"


# -- gathering ---------------------------------------------------------------------------------


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def _timing(svc: Services, name: str, since: float) -> dict[str, Any]:
    rows = svc.db.query(
        "SELECT props FROM events WHERE name = ? AND ts >= ? ORDER BY id DESC LIMIT ?",
        (name, since, SAMPLE),
    )
    seconds = []
    for row in rows:
        ms = json.loads(row["props"]).get("ms")
        if isinstance(ms, int | float) and ms >= 0:
            seconds.append(float(ms) / 1000.0)
    if not seconds:
        return {"n": 0}
    return {
        "n": len(seconds),
        "half_within_s": round(_percentile(seconds, 0.5), 2),
        "p95_s": round(_percentile(seconds, 0.95), 2),
    }


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _world(props: dict[str, Any], worlds: set[str]) -> str:
    world = str(props.get("world") or "")
    if world.startswith("daily") or props.get("form") == "daily":
        return "the daily"
    return world if world in worlds else "custom"


def gather(svc: Services, days: float = 7.0, worlds: set[str] | None = None) -> dict[str, Any]:
    """Everything in one plain dictionary of numbers."""
    db = svc.db
    now = svc.clock.now()
    since = now - days * DAY
    worlds = set(worlds or ())
    known = set(labels(svc))

    def count(sql: str, *params: Any) -> int:
        return int(db.scalar(sql, params) or 0)

    def players_with(name: str, among: str = "") -> int:
        return count(
            f"SELECT COUNT(DISTINCT e.player_id) FROM events e {among} "
            "WHERE e.name = ? AND e.ts >= ? AND e.player_id IS NOT NULL",
            name, since,
        )  # fmt: skip

    # -- the people who arrived in this window, and how far each got --------------------------
    new = "JOIN players p ON p.id = e.player_id AND p.created_at >= %f" % since  # noqa: UP031
    arrived = count("SELECT COUNT(*) FROM players WHERE created_at >= ?", since)
    began = players_with("story.started", new) + count(
        "SELECT COUNT(DISTINCT e.player_id) FROM events e "
        f"{new} WHERE e.name = 'table.joined' AND e.ts >= ? AND e.player_id NOT IN "
        "(SELECT player_id FROM events WHERE name = 'story.started' AND player_id IS NOT NULL)",
        since,
    )
    turn3 = players_with("story.turn3_reached", new)
    finished = count(
        "SELECT COUNT(*) FROM players WHERE created_at >= ? AND stories_finished > 0", since
    )
    returned = count(
        "SELECT COUNT(*) FROM (SELECT e.player_id FROM events e "
        f"{new} WHERE e.name = 'turn.accepted' GROUP BY e.player_id "
        "HAVING COUNT(DISTINCT CAST(e.ts / 86400 AS INTEGER)) >= 3)"
    )
    paid_new = count(
        "SELECT COUNT(DISTINCT y.player_id) FROM payments y JOIN players p ON p.id = y.player_id "
        "WHERE p.created_at >= ? AND y.refunded_at IS NULL",
        since,
    )
    active = count(
        "SELECT COUNT(DISTINCT player_id) FROM events WHERE name = 'turn.accepted' AND ts >= ? "
        "AND player_id IS NOT NULL AND player_id != ''",
        since,
    )

    # -- stories ---------------------------------------------------------------------------------
    by_world: dict[str, dict[str, int]] = {}
    started = ended = 0
    for name, key in (("story.started", "started"), ("story.ended", "finished")):
        for row in db.query("SELECT props FROM events WHERE name = ? AND ts >= ?", (name, since)):
            world = _world(json.loads(row["props"]), worlds)
            by_world.setdefault(world, {"started": 0, "finished": 0})[key] += 1
            if key == "started":
                started += 1
            else:
                ended += 1

    # -- where people came from ------------------------------------------------------------------
    sources: dict[str, Counter[str]] = {}
    for row in db.query(
        "SELECT p.id, p.source, p.stories_finished, "
        "EXISTS (SELECT 1 FROM events e WHERE e.player_id = p.id AND e.name IN "
        "('story.started', 'table.joined')) AS began, "
        "EXISTS (SELECT 1 FROM payments y WHERE y.player_id = p.id AND y.refunded_at IS NULL) "
        "AS paid FROM players p WHERE p.created_at >= ?",
        (since,),
    ):
        tally = sources.setdefault(source_name(row["source"], known, worlds), Counter())
        tally["new"] += 1
        tally["started"] += int(bool(row["began"]))
        tally["finished"] += int(row["stories_finished"] > 0)
        tally["paid"] += int(bool(row["paid"]))

    # -- money -----------------------------------------------------------------------------------
    money = db.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(stars), 0) AS stars, "
        "COALESCE(SUM(usd_received), 0) AS usd, "
        "COALESCE(SUM(refunded_at IS NOT NULL), 0) AS refunds, "
        "COUNT(DISTINCT player_id) AS payers FROM payments WHERE paid_at >= ?",
        (since,),
    )
    spend: dict[str, float] = {}
    for row in db.query(
        "SELECT budget, SUM(cost_usd) AS usd FROM usage_ledger WHERE ts >= ? AND kind != 'manual' "
        "GROUP BY budget ORDER BY usd DESC",
        (since,),
    ):
        spend[str(row["budget"])] = round(float(row["usd"] or 0), 4)
    spent = round(sum(spend.values()), 4)

    ratings = Counter(
        str(json.loads(row["props"]).get("value"))
        for row in db.query(
            "SELECT props FROM events WHERE name = 'feedback.rating' AND ts >= ?", (since,)
        )
    )

    def events(name: str) -> int:
        return svc.events.count(name, since=since)

    # An invitation is a start code too; a card is the one a player passed on.
    cards_opened = sum(
        1
        for row in db.query(
            "SELECT props FROM events WHERE name = 'share.start_code_used' AND ts >= ?", (since,)
        )
        if json.loads(row["props"]).get("kind") == "card"
    )

    ending_rate = _share(ended, started)
    returned_rate = _share(returned, arrived)
    rates = {"ending_rate": ending_rate, "returned_rate": returned_rate}
    return {
        "as_of": datetime.fromtimestamp(now, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days": days,
        "players": {
            "ever": count("SELECT COUNT(*) FROM players"),
            "active": active,
            "new": arrived,
            "new_started_a_story": began,
            "new_reached_turn_3": turn3,
            "new_finished_a_story": finished,
            "new_back_on_3_days": returned,
            "new_paid": paid_new,
            "waiting_in_line": count("SELECT COUNT(*) FROM waitlist WHERE admitted_at IS NULL"),
        },
        "stories": {
            "started": started,
            "finished": ended,
            "ending_rate": ending_rate,
            "by_world": dict(sorted(by_world.items())),
            "tables_hosted": events("table.hosted"),
            "seats_joined": events("table.joined"),
        },
        "speed": {
            "reply": _timing(svc, "turn.delivered", since),
            "first_scene": _timing(svc, "story.scene1_shown", since),
            "asked_to_try_again": events("turn.over_budget"),
            "turns_failed": events("turn.failed"),
        },
        "sources": {name: dict(tally) for name, tally in sorted(sources.items())},
        "sharing": {
            "cards_made": events("share.card_made"),
            "cards_opened": cards_opened,
        },
        "money": {
            "payments": int(money["n"]) if money else 0,
            "payers": int(money["payers"]) if money else 0,
            "stars": int(money["stars"]) if money else 0,
            "usd_received": round(float(money["usd"]), 2) if money else 0.0,
            "refunds": int(money["refunds"]) if money else 0,
            "plans_running": count(
                "SELECT COUNT(*) FROM subscriptions WHERE status IN ('active', 'cancelled') "
                "AND expires_at > ?",
                now,
            ),
            "founders": count("SELECT COUNT(*) FROM founders"),
        },
        "spend": {
            "by_line": spend,
            "total_usd": spent,
            "per_active_player_usd": round(spent / active, 4) if active else None,
        },
        "listening": {
            "ratings": {key: ratings.get(key, 0) for key in ("3", "2", "1")},
            "notes": events("feedback.note"),
            "turns_reported": events("report.turn"),
            "board_votes": events("board.voted"),
            "desk_open": count("SELECT COUNT(*) FROM desk_items WHERE status = 'open'"),
            "desk_overdue": count(
                "SELECT COUNT(*) FROM desk_items WHERE status = 'open' AND due_at IS NOT NULL "
                "AND due_at < ?",
                now,
            ),
        },
        "safety": {
            "hard_lines": events("safety.hardline"),
            "crisis": events("safety.crisis"),
            "minors": events("safety.minor"),
            "softened": events("safety.x_card"),
            "refused": events("turn.refused"),
        },
        "gates": [
            {
                "what": what,
                "now": rates[key],
                "wanted": wanted,
                "met": (rates[key] or 0.0) >= wanted and rates[key] is not None,
            }
            for what, key, wanted in GATES
        ],
    }


# -- saying it ---------------------------------------------------------------------------------


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


def _of(part: int, whole: int) -> str:
    return f"{part:>6}" + (f"   {_pct(_share(part, whole))}" if whole else "")


def render(found: dict[str, Any]) -> str:
    """The same numbers for a person to read."""
    days = found["days"]
    span = "the last day" if days == 1 else f"the last {days:g} days"
    people, stories, speed = found["players"], found["stories"], found["speed"]
    money, spend, heard = found["money"], found["spend"], found["listening"]
    new = people["new"]
    out = [
        f"Paracosm, {span} (to {found['as_of'].replace('T', ' ').replace('Z', ' UTC')})",
        "",
        f"Players: {people['active']} here, {people['ever']} ever, "
        f"{people['waiting_in_line']} waiting in line",
        f"  new                      {new:>6}",
        f"  started a story          {_of(people['new_started_a_story'], new)}",
        f"  reached turn 3           {_of(people['new_reached_turn_3'], new)}",
        f"  finished a story         {_of(people['new_finished_a_story'], new)}",
        f"  back on 3 separate days  {_of(people['new_back_on_3_days'], new)}",
        f"  paid                     {_of(people['new_paid'], new)}",
        "",
        f"Stories: {stories['started']} started, {stories['finished']} finished "
        f"({_pct(stories['ending_rate'])}); {stories['tables_hosted']} tables, "
        f"{stories['seats_joined']} seats taken",
    ]
    for world, tally in stories["by_world"].items():
        out.append(f"  {world:<24} {tally['started']:>5} started {tally['finished']:>5} finished")
    out.append("")
    reply, first = speed["reply"], speed["first_scene"]
    if reply["n"]:
        out.append(
            f"Speed: {reply['n']} replies, half within {reply['half_within_s']:.1f}s, "
            f"95% within {reply['p95_s']:.1f}s"
        )
    else:
        out.append("Speed: no replies timed yet")
    if first["n"]:
        out.append(
            f"  first scene: half within {first['half_within_s']:.1f}s, "
            f"95% within {first['p95_s']:.1f}s ({first['n']} stories)"
        )
    if speed["asked_to_try_again"] or speed["turns_failed"]:
        out.append(
            f"  {speed['asked_to_try_again']} asked to try again, {speed['turns_failed']} failed"
        )
    out.extend(["", "Where new players came from (new / started / finished / paid)"])
    for name, tally in found["sources"].items():
        out.append(
            f"  {name:<24} {tally.get('new', 0):>5} {tally.get('started', 0):>5} "
            f"{tally.get('finished', 0):>5} {tally.get('paid', 0):>5}"
        )
    if not found["sources"]:
        out.append("  nobody new")
    sharing = found["sharing"]
    out.append(f"  cards made {sharing['cards_made']}, opened {sharing['cards_opened']}")
    out.extend(
        [
            "",
            f"Money: {money['payments']} payments from {money['payers']} players, "
            f"{money['stars']} Stars (about ${money['usd_received']:.2f} to us), "
            f"{money['refunds']} refunded; {money['plans_running']} plans running, "
            f"{money['founders']} Founders",
            f"Spent: ${spend['total_usd']:.2f}"
            + (
                f" (${spend['per_active_player_usd']:.3f} for each player who was here)"
                if spend["per_active_player_usd"] is not None
                else ""
            ),
        ]
    )
    for line, usd in spend["by_line"].items():
        out.append(f"  {line:<16} ${usd:.4f}")
    ratings = heard["ratings"]
    out.extend(
        [
            "",
            f"Heard: 👍 {ratings['3']}  👌 {ratings['2']}  👎 {ratings['1']}; "
            f"{heard['notes']} notes, {heard['turns_reported']} turns reported, "
            f"{heard['board_votes']} votes",
            f"Desk: {heard['desk_open']} open"
            + (f", {heard['desk_overdue']} OVERDUE" if heard["desk_overdue"] else ""),
        ]
    )
    safety = found["safety"]
    if any(safety.values()):
        out.append(
            f"Safety: {safety['hard_lines']} hard lines, {safety['crisis']} crisis, "
            f"{safety['minors']} minors, {safety['softened']} softened, {safety['refused']} refused"
        )
    out.extend(["", "Gates"])
    for gate in found["gates"]:
        mark = "met" if gate["met"] else "not yet"
        out.append(
            f"  {gate['what']}: {_pct(gate['now'])} of {_pct(gate['wanted'])} wanted, {mark}"
        )
    return "\n".join(out)


def digest(found: dict[str, Any]) -> str:
    """Yesterday in a few lines, for the maker's chat each morning."""
    people, stories, money = found["players"], found["stories"], found["money"]
    heard, spend, speed = found["listening"], found["spend"], found["speed"]
    lines = [
        "☀️ Yesterday in Paracosm",
        f"{people['active']} people were here ({people['new']} new). "
        f"{stories['started']} stories started, {stories['finished']} finished.",
    ]
    if speed["reply"]["n"]:
        lines.append(
            f"Replies: half within {speed['reply']['half_within_s']:.1f}s, "
            f"95% within {speed['reply']['p95_s']:.1f}s."
        )
    if money["payments"] or money["refunds"]:
        lines.append(
            f"{money['payments']} payments, {money['stars']} Stars, {money['refunds']} refunded."
        )
    lines.append(f"Spent ${spend['total_usd']:.2f}.")
    sharing = found["sharing"]
    if sharing["cards_made"] or sharing["cards_opened"]:
        lines.append(f"Cards: {sharing['cards_made']} made, {sharing['cards_opened']} opened.")
    waiting = [
        f"{heard['desk_open']} at the desk" if heard["desk_open"] else "",
        f"{heard['desk_overdue']} OVERDUE" if heard["desk_overdue"] else "",
        f"{people['waiting_in_line']} in line" if people["waiting_in_line"] else "",
    ]
    if any(waiting):
        lines.append("Waiting on you: " + ", ".join(part for part in waiting if part) + ".")
    trouble = speed["turns_failed"] + speed["asked_to_try_again"]
    if trouble:
        lines.append(
            f"Trouble: {speed['turns_failed']} turns failed, "
            f"{speed['asked_to_try_again']} asked to try again."
        )
    lines.append("More: paracosm stats")
    return "\n".join(lines)


def digest_due(svc: Services, hour_utc: int = 7) -> str | None:
    """The morning digest, once a day, the first time it is asked for after ``hour_utc``.
    Returns nothing when today's has been sent or when there is nothing to say."""
    now = datetime.fromtimestamp(svc.clock.now(), tz=UTC)
    today = now.strftime("%Y-%m-%d")
    if now.hour < hour_utc or svc.db.kv_get(DIGEST_KEY) == today:
        return None
    svc.db.kv_set(DIGEST_KEY, today)
    found = gather(svc, days=1.0)
    quiet = not (found["players"]["active"] or found["money"]["payments"]
                 or found["listening"]["desk_open"])  # fmt: skip
    return None if quiet else digest(found)
