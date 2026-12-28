"""Play in a terminal: the same engine, with a text front end.

``python -m paracosm play --fake-llm`` runs a whole story without a network or a key.
It is how the game loop is exercised in tests and how a prompt change is tried by hand.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable, Iterable, Mapping
from typing import Any, TextIO

from paracosm import RULES_VERSION
from paracosm.app import Services
from paracosm.core.actions import Action, Reply, make_callback
from paracosm.core.engine import Engine
from paracosm.dates import plain
from paracosm.game.models import CampaignState, load_state
from paracosm.store.tables import TableStore

PLATFORM = "terminal"
WIDTH = 84


def format_reply(reply: Reply, width: int = WIDTH) -> str:
    lines: list[str] = []
    if reply.dice_line:
        lines.append(reply.dice_line)
    if reply.kind == "ending" and reply.extra.get("title"):
        lines.append(f"== {reply.extra['title']} ==")
    if reply.kind == "scene" and reply.extra.get("place"):
        lines.append(f"📍 {reply.extra['place']}")  # where the story has come to
    for paragraph in reply.text.split("\n"):
        if reply.kind in ("scene", "ending"):
            wrapped = textwrap.wrap(paragraph, width - 2) or [""]
            lines.extend(f"> {line}" if line else ">" for line in wrapped)
        else:
            lines.extend(textwrap.wrap(paragraph, width) or [""])
    if reply.extra.get("hero_line"):
        lines.extend(["", str(reply.extra["hero_line"])])
    if reply.extra.get("goal_line"):
        lines.extend(["", str(reply.extra["goal_line"])])
    if reply.status_line and reply.kind != "ending":
        lines.extend(["", f"[{reply.status_line}]"])
    if reply.choices and reply.extra.get("risk_line"):
        lines.append(str(reply.extra["risk_line"]))
    if reply.kind == "ending" and reply.extra.get("stats"):
        lines.extend(["", str(reply.extra["stats"])])
    if reply.hint:
        lines.extend(["", f"({reply.hint})"])
    if reply.choices:
        lines.append("")
        for index, choice in enumerate(reply.choices, start=1):
            link = f"  <{choice.url}>" if choice.url else ""
            odds = "" if choice.chance is None else f" · {choice.chance}%"
            lines.append(f"  {index}  {choice.emoji} {choice.label}".rstrip() + odds + link)
    if reply.free_text_hint:
        lines.append(f"  {reply.free_text_hint}")
    return "\n".join(lines)


class TerminalDeliverer:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.last: Reply | None = None
        self.replies: list[Reply] = []

    def begin(self, action: Action, delivery: dict[str, Any]) -> dict[str, Any]:
        return dict(delivery)

    def progress(
        self, action: Action, delivery: dict[str, Any], text: str,
        roll: Mapping[str, Any] | None = None,
    ) -> None:  # fmt: skip
        return None  # the finished reply carries the dice line

    def finish(
        self, action: Action, seq: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        if not delivery.get("shown") and reply.kind != "none":
            self.last = reply
            self.replies.append(reply)
            self.out.write("\n" + plain(format_reply(reply)) + "\n")
            self.out.flush()
        return {**delivery, "shown": True}

    def stale(self, action: Action) -> None:
        self.out.write("\n(That moment has passed.)\n")

    def origin(self, external_id: str) -> dict[str, Any]:
        return {}


class TerminalSession:
    """One local player at one local table."""

    def __init__(self, services: Services, engine: Engine, out: TextIO, who: str = "local") -> None:
        self.svc = services
        self.engine = engine
        self.deliverer = TerminalDeliverer(out)
        engine.register(PLATFORM, self.deliverer)
        self.player = services.identities.player_for(PLATFORM, who, display_name="You")
        # The terminal is the operator's own tool, not a way strangers arrive: whoever sits
        # at it has already agreed to the terms, so stories start without the first-tap card.
        services.identities.confirm_age(self.player.id, services.config.terms_version)
        self.table = services.identities.table_for(
            PLATFORM, who, "private", host_player_id=self.player.id
        )
        self._count = 0

    def _action(self, kind: str, text: str = "", data: dict[str, Any] | None = None) -> Action:
        self._count += 1
        return Action(
            id=f"term:{self.table.id}:{int(self.svc.clock.now() * 1000)}:{self._count}",
            platform=PLATFORM,
            player_id=self.player.id,
            table_id=self.table.id,
            kind=kind,
            text=text,
            data=data or {},
            received_at=self.svc.clock.now(),
        )

    def start(self, world_id: str | None = None) -> Reply | None:
        self.engine.handle(self._action("start", data={"payload": world_id or ""}))
        return self.deliverer.last

    def send(self, line: str) -> Reply | None:
        """Send one line of input, as a player would type it."""
        line = line.strip()
        if not line:
            return self.deliverer.last
        last = self.deliverer.last
        if line.isdigit() and last is not None and 1 <= int(line) <= len(last.choices):
            choice = last.choices[int(line) - 1]
            seq = int(last.extra.get("choice_seq") or 0) if choice.key.isdigit() else 0
            data = {"data": make_callback(RULES_VERSION, seq, choice.key)}
            self.engine.handle(self._action("tap", data=data))
        elif line.startswith("/"):
            name, _, rest = line[1:].partition(" ")
            if name.lower() == "start":
                self.engine.handle(self._action("start", data={"payload": rest.strip()}))
            else:
                self.engine.handle(self._action("command", rest.strip(), {"name": name.lower()}))
        else:
            self.engine.handle(self._action("typed", line))
        return self.deliverer.last

    def ended(self) -> bool:
        return self.deliverer.last is not None and self.deliverer.last.kind == "ending"

    def state(self) -> CampaignState | None:
        """This table's current story, finished or not."""
        with TableStore(self.svc.config.home, self.table.id, self.svc.clock) as store:
            campaign = store.campaign()
            return None if campaign is None else load_state(campaign.state)


def play(
    services: Services,
    engine: Engine,
    *,
    world_id: str | None,
    lines: Iterable[str] | None,
    out: TextIO,
    stop_at_ending: bool = True,
    after_each: Callable[[], object] | None = None,
) -> int:
    """Run a session from a script, or interactively when ``lines`` is None."""
    session = TerminalSession(services, engine, out)
    session.start(world_id)
    if after_each is not None:
        after_each()
    if lines is None:

        def prompt() -> Iterable[str]:
            while True:
                try:
                    yield input("\n> ")
                except EOFError:
                    return

        lines = prompt()
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line in ("/quit", "/exit"):
            break
        session.send(line)
        if after_each is not None:
            after_each()  # background work, such as writing the rest of a story's plan
        if stop_at_ending and session.ended():
            break
    return 0
