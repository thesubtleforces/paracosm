"""One time budget per turn, shared by every model call the turn makes."""

from __future__ import annotations

from paracosm.clock import Clock


class Deadline:
    def __init__(self, clock: Clock, seconds: float) -> None:
        self._clock = clock
        self._end = clock.monotonic() + seconds
        self.seconds = seconds

    def remaining(self) -> float:
        return max(0.0, self._end - self._clock.monotonic())

    @property
    def expired(self) -> bool:
        return self.remaining() <= 0.0

    def allow(self, wanted: float, reserve: float = 0.0) -> float:
        """How long a call may take: what it wants, or what is left after the reserve."""
        return max(0.0, min(wanted, self.remaining() - reserve))
