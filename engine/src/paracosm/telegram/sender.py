"""Pacing and retries for everything the bot sends.

Telegram allows roughly one message a second to a chat, twenty a minute to a group and
thirty a second overall. The sender waits for a slot before each call, so a busy night
slows down gracefully and is never throttled by Telegram itself.

Retries follow one rule: a call is repeated only when repeating it is safe. An edit is
safe to repeat. A send is not, so the engine sends a one-line placeholder first and puts
the real reply in place with an edit (see ``telegram/deliver.py``).
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Mapping
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.telegram.client import (
    TelegramClient,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
)

MAX_FLOOD_WAIT = 60.0


class PacedSender:
    def __init__(
        self,
        client: TelegramClient,
        clock: Clock | None = None,
        *,
        chat_interval: float = 1.0,
        group_per_minute: int = 20,
        global_per_second: int = 30,
    ) -> None:
        self.client = client
        self.clock = clock or SystemClock()
        self.chat_interval = chat_interval
        self.group_per_minute = group_per_minute
        self.global_per_second = global_per_second
        self._lock = threading.Lock()
        self._chat_next: dict[int, float] = {}
        self._group_sent: dict[int, deque[float]] = {}
        self._global_sent: deque[float] = deque()

    def _reserve(self, chat_id: int | None) -> float:
        """Claim the next free slot and return how long to wait for it."""
        with self._lock:
            now = self.clock.monotonic()
            at = now
            while self._global_sent and self._global_sent[0] <= now - 1.0:
                self._global_sent.popleft()
            if len(self._global_sent) >= self.global_per_second:
                at = max(at, self._global_sent[0] + 1.0)
            if chat_id is not None:
                at = max(at, self._chat_next.get(chat_id, 0.0))
                if chat_id < 0:
                    sent = self._group_sent.setdefault(chat_id, deque())
                    while sent and sent[0] <= at - 60.0:
                        sent.popleft()
                    if len(sent) >= self.group_per_minute:
                        at = max(at, sent[0] + 60.0)
                        while sent and sent[0] <= at - 60.0:
                            sent.popleft()
                    sent.append(at)
                self._chat_next[chat_id] = at + self.chat_interval
            self._global_sent.append(at)
            return max(0.0, at - now)

    def call(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        chat_id: int | None = None,
        repeatable: bool = False,
        paced: bool = True,
        attempts: int = 3,
        timeout: float = 15.0,
    ) -> Any:
        """Call the Bot API with pacing.

        ``repeatable`` says the call may be sent again after a timeout without harm.
        Calls that were certainly not applied (a refusal for flooding, an unreachable
        host) are always retried.
        """
        tries = 0
        while True:
            tries += 1
            if paced:
                self.clock.sleep(self._reserve(chat_id))
            try:
                return self.client.call(method, params, timeout=timeout)
            except TelegramError as exc:
                if exc.code == 429 and tries < attempts:
                    self.clock.sleep(min(float(exc.retry_after or 1.0), MAX_FLOOD_WAIT))
                    continue
                if exc.code >= 500 and repeatable and tries < attempts:
                    self.clock.sleep(0.5 * tries)
                    continue
                raise
            except TelegramUnreachable:
                if tries < attempts:
                    self.clock.sleep(0.5 * tries)
                    continue
                raise
            except TelegramTimeout:
                if repeatable and tries < attempts:
                    self.clock.sleep(0.5 * tries)
                    continue
                raise
