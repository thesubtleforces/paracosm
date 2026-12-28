"""One of the maker's own stories, packed for whoever builds the game to look at.

The maker plays a story and something in it is wrong: the scenes stop making sense, the
people in the pictures are not the people in the story, a clip does nothing. Whoever
builds the game has never seen that story, and can only guess at it from a description.
This gathers the story itself into one file: every scene as it was read, every move as
it was made, what the game decided behind each scene, and each picture and clip with the
words whoever made it was given.

Two rules hold it.

It packs the maker's own stories and nobody else's. A player's story is not the maker's
to hand to anybody.

Nothing in it says who anyone is, or lets anyone in: no key, no token, no chat or account
on any platform, and no address of anything. A file's address at Telegram holds the bot's
token, so a picture is fetched and the address is never written down.
"""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from paracosm import __version__
from paracosm.app import Services
from paracosm.dates import plain
from paracosm.game.spine import Spine
from paracosm.media import faces, maps
from paracosm.net import fetch_bytes
from paracosm.store import mediastore
from paracosm.store.tables import CampaignRow, TableStore, TurnRow

# What Telegram lets a bot send as one file is 50 MB. A pack is kept under that with room
# to spare, by leaving out its largest pictures and clips first, and saying which.
MOST_BYTES = 45 * 1024 * 1024
PACKS_DIR = "packs"

# Who somebody is on a platform, and where a message was. None of it is in a pack.
_WHO = frozenset(
    {"origin", "chat_id", "user_id", "external_id", "message_id", "reply_to_message_id",
     "callback_id", "handle", "token", "idem"}
)  # fmt: skip
_ADDRESS = re.compile(r"https?://[^\s\"'<>)\]]+")

# One picture or clip: what Telegram hands back to a bot at most.
MOST_ONE = 20 * 1024 * 1024

Fetch = Callable[[str], bytes]


def vendor_fetch(allowed: Callable[[str], bool]) -> Fetch:
    """A way to fetch what is still at the vendor that made it, where its address lasts
    a day: a hero's portrait that was never sent, the still a clip was made from. Only an
    address ``allowed`` says is the vendor's own is ever asked."""

    def fetch(url: str) -> bytes:
        if not allowed(url):
            raise ValueError("not the vendor's own address")
        return fetch_bytes(url, max_bytes=MOST_ONE, timeout=30.0)[0]

    return fetch


@dataclass(frozen=True)
class Story:
    """One story of the maker's, and the table it was played at."""

    table_id: str
    platform: str
    row: CampaignRow

    @property
    def title(self) -> str:
        return str(self.row.state.get("title") or "A story")

    @property
    def turns(self) -> int:
        return int(self.row.state["turn"])

    @property
    def when(self) -> float:
        return float(self.row.ended_at or self.row.updated_at)


@dataclass
class Pack:
    name: str
    data: bytes
    title: str
    turns: int
    held: int  # pictures and clips inside it
    missing: list[str] = field(default_factory=list)  # and those that could not be had
    left_out: list[str] = field(default_factory=list)  # or were too large to carry


def own_stories(svc: Services) -> list[Story]:
    """The maker's own stories, newest first: those played alone, in their chat with the
    bot and in the app. A table of several is not theirs alone, and is not listed."""
    owner = svc.config.owner_telegram_id
    player = svc.identities.find_player("telegram", owner) if owner is not None else None
    found: list[Story] = []
    for table_id in svc.identities.private_tables_of(player.id) if player is not None else []:
        table = svc.identities.get_table(table_id)
        # A table nothing is kept for has no folder, and looking must not make it one.
        if table is not None and TableStore.exists(svc.config.home, table_id):
            with TableStore(svc.config.home, table_id, svc.clock) as store:  # it only reads
                found.extend(Story(table_id, table.platform, row) for row in store.campaigns())
    return sorted(found, key=lambda story: story.when, reverse=True)


def newest_played(stories: list[Story]) -> int:
    """Which story `paracosm story pack` packs when it is not told: the newest that has
    been played at all. The owner finished a story, tapped "Continue this story", and
    packed: the newest was then a minute old, and held an opening and nothing else."""
    return next((n for n, story in enumerate(stories) if story.turns > 0), 0)


def _turns(n: int) -> str:
    return f"{n} turn{'' if n == 1 else 's'}"


def _day(ts: float) -> str:
    return time.strftime("%d %b %H:%M", time.gmtime(ts)).lstrip("0") + " UTC"


def listing(stories: list[Story]) -> list[str]:
    """A line for each story, numbered as `paracosm story pack` counts them."""
    lines = []
    for n, story in enumerate(stories, start=1):
        how = "ended" if story.row.status == "ended" else "open"
        where = "Telegram" if story.platform == "telegram" else "the app"
        lines.append(
            f"  {n}  {story.title} · {_turns(story.turns)} · {how} · {_day(story.when)} · {where}"
        )
    return lines


def scrubbed(value: Any) -> Any:
    """A copy with nothing in it that says who anyone is on a platform, and with every
    address reduced to where it leads: an address can be a way in."""
    if isinstance(value, Mapping):
        return {str(k): scrubbed(v) for k, v in value.items() if str(k) not in _WHO}
    if isinstance(value, (list, tuple)):
        return [scrubbed(each) for each in value]
    if isinstance(value, str):
        return _ADDRESS.sub(lambda m: f"<an address at {urlparse(m.group()).hostname}>", value)
    return value


def _lines(rows: Iterable[Any]) -> bytes:
    text = "".join(
        json.dumps(scrubbed(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows
    )
    return text.encode("utf-8")


def _whole(value: Any) -> bytes:
    return (
        json.dumps(scrubbed(value), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    ).encode()


def _move(turn: TurnRow) -> str:
    """What the player did, as they did it: their own words, or the choice they tapped."""
    kind, said = str(turn.action.get("kind") or ""), str(turn.action.get("text") or "").strip()
    check = (turn.work.get("resolution") or {}).get("check") or {}
    if kind == "tap" and check.get("source") == "choice" and check.get("intent"):
        return f"> tapped: {check['intent']}"
    if kind == "tap":
        return "> tapped a button"
    if kind == "system":
        return "(said by the game, unasked)"
    return f"> {kind}: {said}" if said else f"> {kind or 'a move'}"


def as_read(turns: list[TurnRow]) -> str:
    return plain(_as_read(turns))  # a file is read in the game's own words (``dates``)


def _as_read(turns: list[TurnRow]) -> str:
    """The story as its player read it, scene by scene: the move, the roll's line, the
    scene, the line under it, and the choices it offered. Nothing here was hidden from
    them, so this is the part that can be read cold by somebody judging the story."""
    parts: list[str] = []
    for n, turn in enumerate(turns, start=1):
        reply = turn.reply or {}
        block = [f"== {n} " + "=" * 60, _move(turn)]
        if reply.get("dice_line"):
            block.append(str(reply["dice_line"]))
        block.append("")
        extra = reply.get("extra") or {}
        # In the order a chat shows them: a built story's name and what it says first,
        # where the scene is, the scene, and under it who they are and what they are after.
        if extra.get("premise"):
            block.extend([str(extra.get("title") or "").strip(), str(extra["premise"]), ""])
        if extra.get("place"):
            block.append(f"📍 {extra['place']}")
        block.append(str(reply.get("text") or "").strip())
        for line in (extra.get("hero_line"), extra.get("goal_line")):
            if line:
                block.extend(["", str(line)])
        if reply.get("status_line"):
            block.extend(["", f"[{reply['status_line']}]"])
        if extra.get("risk_line"):
            block.append(str(extra["risk_line"]))
        for choice in reply.get("choices") or []:
            chance = f" · {choice['chance']}%" if choice.get("chance") is not None else ""
            risk = f" · risks {choice['risk']}" if choice.get("risk") else ""
            block.append(f"  {choice.get('emoji') or '-'} {choice.get('label')}{chance}{risk}")
        if reply.get("hint"):
            block.extend(["", str(reply["hint"])])
        parts.append("\n".join(block))
    return str(scrubbed("\n\n".join(parts) + "\n"))


def _kind_of(data: bytes) -> str:
    """What a fetched file is, from how it begins: a pack names its files honestly."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:4] == b"OggS":
        return "ogg"
    return "bin"


def _slug(words: str) -> str:
    kept = "".join(ch.lower() if ch.isascii() and ch.isalnum() else " " for ch in words).split()
    return "-".join(kept)[:48].strip("-") or "story"


def _turn_records(
    svc: Services, story: Story, turns: list[TurnRow], journal: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Each scene with what stood behind it: how the move was ruled and rolled, what the
    journal says code did to steer it, what pictures it asked for, and which model
    answered how fast."""
    calls: dict[str, list[dict[str, Any]]] = {}
    for row in svc.db.query(
        "SELECT turn_id, kind, role, model, tokens_in, tokens_out, tokens_reasoning, cost_usd, "
        "latency_ms, ok, note FROM usage_ledger WHERE table_id = ? AND turn_id IS NOT NULL "
        "ORDER BY id",
        (story.table_id,),
    ):
        call = {key: value for key, value in dict(row).items() if key != "turn_id"}
        calls.setdefault(str(row["turn_id"]), []).append(call)
    noted = {int(entry["seq"]): entry for entry in journal if entry.get("seq") is not None}
    records = []
    for n, turn in enumerate(turns, start=1):
        records.append(
            {
                "scene": n,
                "seq": turn.seq,
                # When the move came, when its scene was written, and when it was shown.
                "at": turn.created_at,
                "written_at": turn.committed_at,
                "shown_at": turn.delivered_at,
                "move": {"kind": turn.action.get("kind"), "text": turn.action.get("text")},
                "behind": turn.work,
                "journal": noted.get(turn.seq),
                "reply": turn.reply,
                "asked_for": [each for each in turn.outbox if each.get("kind") == "job"],
                "calls": calls.get(turn.id, []),
            }
        )
    return records


def _media(
    svc: Services, story: Story, turns: list[TurnRow], fetch: Fetch | None, made: Fetch | None
) -> tuple[list[dict[str, Any]], dict[str, bytes], list[str]]:
    """What the story showed: a line for each picture, clip and voice with what was asked
    of whoever made it, and the files themselves where they can still be had. ``fetch``
    brings back what the platform was sent, by the platform's name for it. ``made``
    brings what was made and never sent from the vendor, by its address, while that
    lasts."""
    scene_of = {turn.seq: n for n, turn in enumerate(turns, start=1)}
    rows: list[dict[str, Any]] = []
    files: dict[str, bytes] = {}
    missing: list[str] = []
    for row in svc.db.query(
        "SELECT kind, status, seq, handle, url, cost_usd, detail, created_at FROM media "
        "WHERE campaign_id = ? ORDER BY created_at, id",
        (story.row.id,),
    ):
        scene = scene_of.get(int(row["seq"])) if row["seq"] is not None else None
        entry: dict[str, Any] = {
            "kind": row["kind"], "status": row["status"], "scene": scene,
            "cost_usd": row["cost_usd"], "note": row["detail"], "at": row["created_at"],
            "file": None,
        }  # fmt: skip
        ways = ((fetch, row["handle"]), (made, row["url"]))
        how = next(((way, str(at)) for way, at in ways if way is not None and at), None)
        if how is not None:
            label = f"scene {scene} {row['kind']}" if scene else str(row["kind"])
            try:
                data = how[0](how[1])
            except Exception as exc:  # one picture that is gone does not lose the rest
                missing.append(f"{label}: {type(exc).__name__}")
            else:
                # Named by its scene and what it is; a second of the same is numbered.
                stem = f"pictures/{scene or 0:02d}-{row['kind']}"
                again = len([known for known in files if known.startswith(stem)])
                name = f"{stem}-{again + 1}" if again else stem
                entry["file"] = f"{name}.{_kind_of(data)}"
                files[entry["file"]] = data
        rows.append(entry)
    return rows, files, missing


def _beside(
    svc: Services, story: Story, store: TableStore, spine: Spine | None
) -> dict[str, bytes]:
    """What stands beside the story and was never sent as a scene's picture: the faces of
    its people, its map, and the pictures kept for it (the one it opened on, its hero's
    portrait, the one it ended on)."""
    home, state = svc.config.home, story.row.state
    style, world = str(state.get("style") or ""), str(state.get("world_id") or "")
    files: dict[str, bytes] = {}
    seen: set[Path] = set()

    def add(name: str, path: Path | None) -> None:
        found = mediastore.whole(path)  # a picture, whole, or it is not packed
        if path is not None and found is not None:
            seen.add(path)
            files[f"{name}{path.suffix}"] = found[0]

    def held(key: str) -> Path | None:
        """Drawn for this story alone, and kept beside it."""
        kept = store.meta_get(key)
        return mediastore.find(home, story.table_id, story.row.id, str(kept)) if kept else None

    # A face or a map is drawn on this machine when its story's plan is written, or for
    # one story alone when the story is somebody's own.
    for person in spine.people if spine is not None else []:
        file = faces.face_name(style, person.look)
        drawn = faces.find(home / "worlds", world, file)
        add(f"faces/{_slug(person.name)}", drawn or held(f"{faces.KEPT_KEY}{story.row.id}:{file}"))
    if spine is not None:
        charted = maps.find(home / "worlds", world, maps.map_name(style, spine.places))
        add("map", charted or held(f"{maps.KEPT_KEY}{story.row.id}"))
    # Whatever else is kept beside the story, each once.
    rest = [p for p in mediastore.kept(home, story.table_id, story.row.id) if p not in seen]
    for n, path in enumerate(rest, start=1):
        add(f"kept/{n:02d}", path)
    return files


def _scene_stepped_into(svc: Services, story: Story, store: TableStore) -> dict[str, Any] | None:
    """The scene to step into, if the story had one: the world as it was written, or
    the moment as it was staged for the story's last decision (its opening shot, and
    the sentence for each choice), and what became of each try, with what its page said
    of itself (how far it got, the vendor's short code, where it was opened, what its
    buttons did, which act was tapped). Never a pass, a token, or the vendor's name for
    a run."""
    tries = [
        dict(row)
        for row in svc.db.query(
            "SELECT means, status, cap_seconds, tries, seconds, cost_usd, ended_reason, "
            "created_at, live_at, updated_at, page_step, page_why, page_in, page_did, "
            "model, seq, deed, deed_at "
            "FROM walks WHERE campaign_id = ? ORDER BY created_at",
            (story.row.id,),
        )
    ]
    kept = store.meta_get(f"walk:{story.row.id}")
    staged = store.meta_get(f"act:{story.row.id}")
    if not tries and not kept:  # a staged moment is never without the try that asked for it
        return None

    def written(words: str | None) -> Any:
        try:
            return json.loads(words).get("scene") if words else None
        except ValueError:  # not what the game wrote: the tries are still worth having
            return None

    return {"world": written(kept), "moment": written(staged), "tries": tries}


def _fitted(files: dict[str, bytes], room: int) -> tuple[dict[str, bytes], list[str]]:
    """The pictures and clips that fit: the largest are left out first, and named."""
    kept, left_out = dict(files), []
    while kept and sum(len(data) for data in kept.values()) > room:
        largest = max(kept, key=lambda name: len(kept[name]))
        left_out.append(f"{largest} ({len(kept.pop(largest)) // 1024} KB)")
    return kept, left_out


def _about(story: Story, pack: Pack, now: float) -> str:
    row = story.row
    lines = [
        f"{pack.title}",
        "",
        "One story of the maker's own, packed for whoever builds the game.",
        f"Packed {_day(now)} by version {__version__}.",
        f"{row.form} · rated {row.rating} · {row.status} · {_turns(pack.turns)} · "
        f"played {'in Telegram' if story.platform == 'telegram' else 'in the app'}.",
        "",
        "It holds the story's hidden plan, so it gives the story away: it is not for posting",
        "anywhere public. It holds no key, no token, and no chat or account of anybody's.",
        "",
        "story.txt      every scene as it was read, with the move that led to it",
        "turns.jsonl    each scene with what stood behind it: how the move was ruled and",
        "               rolled, how code steered the scene, what it asked to have drawn,",
        "               which model answered and how fast",
        "state.json     the story as it stands",
        "plan.json      its hidden plan",
        "rolls.jsonl    every roll",
        "media.jsonl    each picture, clip and voice: what was asked for, what became of it",
        "pictures/      the ones that could be fetched back, named by scene",
        "faces/ map.*   the faces of the story's people and its map, as its player saw them",
        "kept/          the pictures kept beside the story",
        "events.jsonl   what the game noted while it was played",
        "walk.json      the scene to step into, if it had one: a place, or its last decision",
    ]
    if pack.missing:
        lines += ["", "Could not be fetched back:"] + [f"  {each}" for each in pack.missing]
    if pack.left_out:
        lines += ["", "Left out, to keep this one file small enough to send:"]
        lines += [f"  {each}" for each in pack.left_out]
    return "\n".join(lines) + "\n"


def build(
    svc: Services, story: Story, fetch: Fetch | None = None, made: Fetch | None = None
) -> Pack:
    """Pack one story. ``fetch`` brings a picture back by the name the platform gave it
    when it was sent, and ``made`` brings one that was never sent from the vendor that
    made it. Without them the pack holds the words and what is kept on disk."""
    row = story.row
    with TableStore(svc.config.home, story.table_id, svc.clock) as store:  # it only reads
        turns = [t for t in store.turns_after(0, limit=100_000) if t.campaign_id == row.id]
        journal = store.journal_tail(row.id, limit=100_000)
        rolls = store.roll_log(row.id)
        spine = Spine.from_json(row.spine) if row.spine else None
        beside = _beside(svc, story, store, spine)
        walk = _scene_stepped_into(svc, story, store)
    media, pictures, missing = _media(svc, story, turns, fetch, made)
    since, until = row.created_at - 5.0, story.when + 1800.0
    events = [
        {"at": e["ts"], "name": e["name"], "props": json.loads(e["props"] or "{}")}
        for e in svc.db.query(
            "SELECT ts, name, props FROM events WHERE table_id = ? AND ts BETWEEN ? AND ? "
            "ORDER BY id",
            (story.table_id, since, until),
        )
    ]
    words: dict[str, bytes] = {
        "story.txt": as_read(turns).encode("utf-8"),
        "turns.jsonl": _lines(_turn_records(svc, story, turns, journal)),
        "state.json": _whole(row.state),
        "plan.json": _whole(row.spine or {}),
        "rolls.jsonl": _lines(rolls),
        "media.jsonl": _lines(media),
        "events.jsonl": _lines(events),
    }
    if walk is not None:
        words["walk.json"] = _whole(walk)
    room = MOST_BYTES - sum(len(data) for data in words.values())
    carried, left_out = _fitted({**pictures, **beside}, room)
    stamp = time.strftime("%Y%m%d-%H%M", time.gmtime(svc.clock.now()))
    pack = Pack(
        name=f"paracosm-story-{_slug(story.title)}-{stamp}.zip", data=b"", title=story.title,
        turns=story.turns, held=len(carried), missing=missing, left_out=left_out,
    )  # fmt: skip
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("READ-ME.txt", _about(story, pack, svc.clock.now()))
        for name, data in {**words, **carried}.items():
            out.writestr(name, data)
    pack.data = held.getvalue()
    return pack


def keep(svc: Services, pack: Pack) -> Path:
    """Write a pack beside the game's data, for nobody but the game's own user to read."""
    folder = svc.config.home / PACKS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    path = folder / pack.name
    path.write_bytes(pack.data)
    path.chmod(0o600)
    return path
