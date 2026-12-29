"""A clip of a scene's act, as its player's own browser recorded it.

The video vendor keeps no recording of a directed scene: its picture goes from the
model's maker straight to the player's browser. So the browser is the only place a clip
of it can be made. The scene's page records the seconds of the act and hands the file
over, and the game makes it into an ordinary video file, which is what a chat plays.

A browser records in pieces, as the vendor does, so the rewriting is the same
(``media/mp4.py``). What is handed over is anybody's bytes: it is read as a recording or
turned away, and nothing of it is trusted. A clip is the picture a phone's chat app can
play (H.264), of a length and a size a scene's act can have, and nothing else.

Checked against real recordings made by Chromium 158 (29 December 2026): H.264 with
sound and without, rewritten, each loads and plays in a browser with the same length,
size and sound (two of them are kept as this module's tests' fixtures). Not checked
against Safari's, which no machine here runs: a recording it makes in one piece is taken
as it is, and one in pieces is rewritten as any other.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from paracosm.media.mp4 import Box, NotAClip, boxes, child, defragment

MAX_BYTES = 16 * 1024 * 1024  # an act is twenty seconds: this is many times one
MAX_SECONDS = 90.0
MIN_SECONDS = 1.0
MAX_SIDE = 4096
PICTURES = (b"avc1", b"avc3")  # H.264, which every phone's chat app plays
SOUNDS = (b"mp4a", b"Opus", b"opus")


@dataclass(frozen=True)
class ActClip:
    data: bytes  # an ordinary MP4
    seconds: float
    wide: int
    high: int
    sound: bool

    @property
    def words(self) -> str:
        """What it is, for the game's maker: its length, its size, and whether it has sound."""
        sound = "with sound" if self.sound else "no sound"
        return f"{round(self.seconds)} seconds, {self.wide} by {self.high}, {sound}"


def _kind(data: bytes, trak: Box) -> bytes:
    """What a track holds, as the file itself names it: the kind of its first sample."""
    described = child(data, trak, b"mdia", b"minf", b"stbl", b"stsd")
    if described is None or described.end - described.body < 16:
        raise NotAClip("a track does not say what it holds")
    found: bytes = struct.unpack_from(">4s", data, described.body + 12)[0]
    return found


def read(data: bytes) -> ActClip:
    """An ordinary video file from what a page recorded. Raises ``NotAClip`` for anything
    that is not a recording of a scene's act: too large, too long, too short, no picture
    a chat can play, or not a recording at all."""
    if len(data) > MAX_BYTES:
        raise NotAClip("more than a clip of an act can be")
    try:
        whole = _whole(data)
        return _described(data if whole else defragment(data))
    except (struct.error, IndexError) as wrong:
        raise NotAClip(f"the recording could not be read ({type(wrong).__name__})") from None


def _whole(data: bytes) -> bool:
    """Whether the file is an ordinary one already, with its one index and no pieces."""
    kinds = [found.kind for found in boxes(data, 0, len(data))]
    return b"moof" not in kinds and all(kind in kinds for kind in (b"ftyp", b"moov", b"mdat"))


def _described(made: bytes) -> ActClip:
    moov = next(b for b in boxes(made, 0, len(made)) if b.kind == b"moov")
    mvhd = child(made, moov, b"mvhd")
    if mvhd is None:
        raise NotAClip("the file does not say how it keeps time")
    long = made[mvhd.body] == 1
    scale, lasts = struct.unpack_from(
        ">IQ" if long else ">II", made, mvhd.body + (20 if long else 12)
    )
    seconds = lasts / scale if scale else 0.0
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise NotAClip("not the length of a scene's act")
    wide = high = 0
    sound = False
    for trak in (b for b in boxes(made, moov.body, moov.end) if b.kind == b"trak"):
        kind = _kind(made, trak)
        if kind in SOUNDS:
            sound = True
        elif kind in PICTURES and not wide:
            tkhd = child(made, trak, b"tkhd")
            if tkhd is None:
                raise NotAClip("the picture does not say its size")
            # Its size is the last thing a track's header says, in sixteenths of sixteenths.
            wide, high = (side >> 16 for side in struct.unpack_from(">II", made, tkhd.end - 8))
        else:
            raise NotAClip("it holds something a chat does not play")
    if not (0 < wide <= MAX_SIDE and 0 < high <= MAX_SIDE):
        raise NotAClip("it has no picture a chat can play")
    return ActClip(made, seconds, wide, high, sound)
