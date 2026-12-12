"""Closing the loop: the things the maker does that players then hear about.

Each of these is one act by the maker (a command, or a tap in their own chat) and a
message to exactly the people it concerns, once each. The messages are queued; the
running game sends them, behind whatever each player's story is doing.
"""

from __future__ import annotations

from dataclasses import dataclass

from paracosm.app import Services
from paracosm.community.board import ASKED, BoardError, BoardItem
from paracosm.community.news import NewsItem

MAX_NOTE = 1200
FIRST_WORDS = 70


@dataclass(frozen=True)
class Shipped:
    item: BoardItem
    told: int
    news: NewsItem | None


def maker_name(svc: Services) -> str:
    return str(svc.config.section("maker").get("name") or "").strip()


def to_board(svc: Services, desk_item_id: str, title: str = "") -> BoardItem:
    """Turn something a player told the desk into an item on the board, with that player
    remembered as the one who asked."""
    note = svc.desk.find(desk_item_id)
    if note is None:
        raise BoardError("there is no such note on the desk")
    words = " ".join((title or note.text or "").split())
    if not words:
        raise BoardError("that note has no words: give the item a title")
    if not title and len(words) > FIRST_WORDS:
        words = words[:FIRST_WORDS].rsplit(" ", 1)[0] + "..."
    item = svc.board.add(words, note.text if title else "", asked_by=note.player_id)
    svc.desk.tag(note.id, "board")
    svc.events.log("board.added", player_id=note.player_id, item=item.id, source="desk")
    if note.player_id:
        svc.sales.tell(
            note.player_id, "board.yours_is_on", job_id=f"tell:board:{item.id}:{note.player_id}",
            title=item.title,
        )  # fmt: skip
    return item


def ship(svc: Services, item_id: str, note: str = "") -> Shipped:
    """Mark an item shipped, write it into the news, and tell everyone who asked for it
    or voted for it. Each of them hears once, however often this is run."""
    before = svc.board.find(item_id)
    if before is None:
        raise BoardError("there is no such item")
    if before.status == "shipped":
        return Shipped(before, 0, None)  # said already: nobody hears twice
    item, voices = svc.board.ship(before.id, note)
    entry = svc.news.post(item.title, note, kind="shipped")
    for player_id, kind in voices:
        svc.sales.tell(
            player_id,
            "board.shipped_asked" if kind == ASKED else "board.shipped_voted",
            job_id=f"tell:ship:{item.id}:{player_id}",
            buttons=[(svc.strings.t("board.credit_me"), f"credit:{item.id}")],
            title=item.title,
            note=f" {note.strip()}" if note.strip() else "",
        )
    return Shipped(item, len(voices), entry)


AWAY_KEY = "maker:away_until"
NOTE_KEY = "maker:last_note"
NOTE_EVERY = 7 * 86_400.0  # players were promised no more than one note a week


def away_until(svc: Services) -> float | None:
    """When the maker has said they will be back, if that is still ahead."""
    raw = svc.db.kv_get(AWAY_KEY)
    try:
        back = float(raw) if raw else 0.0
    except ValueError:
        return None
    return back if back > svc.clock.now() else None


def set_away(svc: Services, days: float) -> float | None:
    """Say the maker is away for this many days from now (0 or less: back)."""
    if days <= 0:
        svc.db.kv_set(AWAY_KEY, "0")
        return None
    back = svc.clock.now() + days * 86_400.0
    svc.db.kv_set(AWAY_KEY, f"{back:.0f}")
    return back


def day_name(when: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(when, tz=UTC).strftime("%A")


def send_note(svc: Services, text: str, *, force: bool = False) -> tuple[NewsItem, int]:
    """A note from the maker, in the maker's own name, to the players who asked for notes
    and to nobody else. They were told there would be no more than one a week."""
    text = text.strip()[:MAX_NOTE]
    if not text:
        raise ValueError("a note needs words")
    last = float(svc.db.kv_get(NOTE_KEY, "0") or 0)
    since = svc.clock.now() - last
    if last and since < NOTE_EVERY and not force:
        days = max(1, round((NOTE_EVERY - since) / 86_400.0))
        raise ValueError(
            f"a note went out {since / 86_400.0:.0f} days ago, and players were promised no "
            f"more than one a week: wait {days} more days, or post it to the news instead"
        )
    svc.db.kv_set(NOTE_KEY, f"{svc.clock.now():.0f}")
    entry = svc.news.post(text.split("\n", 1)[0][:80], text, kind="note")
    wanting = svc.identities.wanting_notes()
    name = maker_name(svc)
    for player_id in wanting:
        svc.sales.tell(
            player_id, "maker.note" if name else "maker.note_unsigned",
            job_id=f"tell:note:{entry.id}:{player_id}", text=text, maker=name,
        )  # fmt: skip
    svc.events.log("note.sent", to=len(wanting))
    return entry, len(wanting)


def month_start(now: float) -> float:
    """The first moment of the month ``now`` falls in, in UTC."""
    from datetime import UTC, datetime

    moment = datetime.fromtimestamp(now, tz=UTC)
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def close_pick(svc: Services) -> BoardItem | None:
    """End this month's Founders' Pick: the most picked item moves to Next, and the news
    says so. None if nobody picked."""
    results = svc.board.picks(month_start(svc.clock.now()))
    if not results:
        return None
    winner, count = results[0]
    moved = svc.board.move(winner.id, "next")
    svc.board.set_pick(winner.id, False)
    svc.news.post(
        svc.strings.t("pick.news_title", title=winner.title),
        svc.strings.t("pick.news_body", n=count),
    )
    return moved
