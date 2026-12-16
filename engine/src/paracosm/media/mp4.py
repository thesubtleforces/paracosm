"""A recording that arrives in pieces, made into one ordinary MP4.

The video vendor keeps a clip's recording as a list of pieces: one that describes the
tracks, then a few seconds of picture and sound in each piece after it. Joined end to end
they are a *fragmented* MP4, a file with its index spread through it, made to be read as
it arrives. A chat app wants the ordinary kind, with one index at the front. This module
rewrites the one into the other. Nothing is decoded and nothing is encoded: the same
pictures and the same sound, indexed again.

It needs no program on the server (the same could be done by ffmpeg, where there is one).
It understands what such recordings hold and no more: a handful of tracks, samples
described by ``moof``, ``traf`` and ``trun``, a file under four gigabytes. Anything else
raises ``NotAClip``, and whoever asked makes the clip another way.

Checked against a real recording from the vendor (14 December 2026): the rewritten file
decodes to the same pictures and the same sound, frame for frame, and plays in a browser.
A track that begins a few hundredths of a second after the other begins with it here.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAX_SAMPLES = 200_000  # far beyond a minute of anything: more, and the file is not a clip
MAX_TRACKS = 4


class NotAClip(ValueError):
    """The bytes are not a recording this module can rewrite."""


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int  # where the box begins in the file
    body: int  # where its contents begin
    end: int  # one past its last byte


@dataclass
class Track:
    id: int
    timescale: int
    trak: Box
    # What a piece falls back on when it does not say for itself.
    default_duration: int = 0
    default_size: int = 0
    default_flags: int = 0
    sizes: list[int] = field(default_factory=list)
    durations: list[int] = field(default_factory=list)
    offsets: list[int] = field(default_factory=list)  # when a picture shows, after its turn
    keys: list[bool] = field(default_factory=list)  # pictures that stand by themselves
    # Each run of samples: where it is in the file it came from, its bytes, how many.
    chunks: list[tuple[int, int, int]] = field(default_factory=list)

    @property
    def duration(self) -> int:
        return sum(self.durations)


def boxes(data: bytes, start: int, end: int) -> list[Box]:
    """The boxes that lie side by side between two places in the file."""
    found = []
    at = start
    while at + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, at)
        head = 8
        if size == 1:
            if at + 16 > end:
                raise NotAClip("a box runs past the end")
            size = struct.unpack_from(">Q", data, at + 8)[0]
            head = 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            raise NotAClip("a box runs past the end")
        found.append(Box(kind, at, at + head, at + size))
        at += size
    return found


def child(data: bytes, parent: Box, *path: bytes) -> Box | None:
    """The box reached by going down through boxes of these kinds, if there is one."""
    here = parent
    for kind in path:
        inside = next((b for b in boxes(data, here.body, here.end) if b.kind == kind), None)
        if inside is None:
            return None
        here = inside
    return here


def box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", len(body) + 8, kind) + body


def _full(kind: bytes, version: int, *parts: bytes) -> bytes:
    return box(kind, struct.pack(">I", version << 24), *parts)


def _version(data: bytes, header: Box) -> int:
    return data[header.body]


def _tracks(data: bytes, moov: Box) -> dict[int, Track]:
    tracks: dict[int, Track] = {}
    for trak in (b for b in boxes(data, moov.body, moov.end) if b.kind == b"trak"):
        tkhd = child(data, trak, b"tkhd")
        mdhd = child(data, trak, b"mdia", b"mdhd")
        described = child(data, trak, b"mdia", b"minf", b"stbl", b"stsd")
        if tkhd is None or mdhd is None or described is None:
            raise NotAClip("a track has no description")
        track_id = struct.unpack_from(">I", data, tkhd.body + (20 if _version(data, tkhd) else 12))[
            0
        ]
        scale = struct.unpack_from(">I", data, mdhd.body + (20 if _version(data, mdhd) else 12))[0]
        if not scale:
            raise NotAClip("a track keeps no time")
        tracks[track_id] = Track(track_id, scale, trak)
    mvex = child(data, moov, b"mvex")
    for trex in boxes(data, mvex.body, mvex.end) if mvex else []:
        if trex.kind != b"trex":
            continue
        track_id, _, duration, size, flags = struct.unpack_from(">IIIII", data, trex.body + 4)
        if track_id in tracks:
            track = tracks[track_id]
            track.default_duration, track.default_size, track.default_flags = duration, size, flags
    if not tracks or len(tracks) > MAX_TRACKS:
        raise NotAClip("not a recording's tracks")
    return tracks


def _piece(data: bytes, moof: Box, tracks: dict[int, Track]) -> None:
    """Read one piece's samples into their tracks."""
    ended: int | None = None  # where the samples of the track before this one ended
    for traf in (b for b in boxes(data, moof.body, moof.end) if b.kind == b"traf"):
        tfhd = child(data, traf, b"tfhd")
        if tfhd is None:
            raise NotAClip("a piece names no track")
        flags = struct.unpack_from(">I", data, tfhd.body)[0] & 0xFFFFFF
        track = tracks.get(struct.unpack_from(">I", data, tfhd.body + 4)[0])
        if track is None:
            raise NotAClip("a piece is of a track the file does not have")
        at = tfhd.body + 8
        # Where this track's samples are counted from: where it says, or the start of the
        # piece, or (the old way) where the track before it left off.
        base = moof.start
        if flags & 0x1:
            base = struct.unpack_from(">Q", data, at)[0]
            at += 8
        elif not flags & 0x20000 and ended is not None:
            base = ended
        if flags & 0x2:
            at += 4
        duration, size, sample_flags = (
            track.default_duration,
            track.default_size,
            track.default_flags,
        )
        if flags & 0x8:
            duration = struct.unpack_from(">I", data, at)[0]
            at += 4
        if flags & 0x10:
            size = struct.unpack_from(">I", data, at)[0]
            at += 4
        if flags & 0x20:
            sample_flags = struct.unpack_from(">I", data, at)[0]
        follows = base  # a run that does not say where it is follows the one before it
        for trun in (b for b in boxes(data, traf.body, traf.end) if b.kind == b"trun"):
            follows = _run(data, trun, track, base, follows, (duration, size, sample_flags))
        ended = follows


def _run(
    data: bytes, trun: Box, track: Track, base: int, follows: int, usual: tuple[int, int, int]
) -> int:
    """One run of samples. Returns where its bytes end in the file."""
    head = struct.unpack_from(">I", data, trun.body)[0]
    version, flags = head >> 24, head & 0xFFFFFF
    count = struct.unpack_from(">I", data, trun.body + 4)[0]
    at = trun.body + 8
    where = follows
    if flags & 0x1:
        where = base + struct.unpack_from(">i", data, at)[0]
        at += 4
    first_flags = None
    if flags & 0x4:
        first_flags = struct.unpack_from(">I", data, at)[0]
        at += 4
    if count > MAX_SAMPLES or len(track.sizes) + count > MAX_SAMPLES:
        raise NotAClip("too many samples to be a clip")
    width = 4 * sum(1 for bit in (0x100, 0x200, 0x400, 0x800) if flags & bit)
    if at + count * width > trun.end:
        raise NotAClip("a run of samples is cut short")
    total = 0
    for index in range(count):
        duration, size, sample_flags = usual
        offset = 0
        if flags & 0x100:
            duration = struct.unpack_from(">I", data, at)[0]
            at += 4
        if flags & 0x200:
            size = struct.unpack_from(">I", data, at)[0]
            at += 4
        if flags & 0x400:
            sample_flags = struct.unpack_from(">I", data, at)[0]
            at += 4
        if flags & 0x800:
            offset = struct.unpack_from(">i" if version else ">I", data, at)[0]
            at += 4
        if index == 0 and first_flags is not None:
            sample_flags = first_flags
        track.sizes.append(size)
        track.durations.append(duration)
        track.offsets.append(offset)
        track.keys.append(not sample_flags & 0x10000)
        total += size
    if where < 0 or where + total > len(data):
        raise NotAClip("a piece's samples are not in the file")
    if count:
        track.chunks.append((where, total, count))
    return where + total


def _runs(values: list[int]) -> list[tuple[int, int]]:
    """The same list as (how many in a row, value)."""
    out: list[tuple[int, int]] = []
    for value in values:
        if out and out[-1][1] == value:
            out[-1] = (out[-1][0] + 1, value)
        else:
            out.append((1, value))
    return out


def _index(track: Track, described: bytes, places: list[int]) -> bytes:
    """One track's index: every sample's length, its time and its place."""
    parts = [described]
    runs = _runs(track.durations)
    parts.append(
        _full(b"stts", 0, struct.pack(">I", len(runs)),
              *(struct.pack(">II", count, value) for count, value in runs))
    )  # fmt: skip
    if any(track.offsets):
        signed = min(track.offsets) < 0
        runs = _runs(track.offsets)
        parts.append(
            _full(b"ctts", 1 if signed else 0, struct.pack(">I", len(runs)),
                  *(struct.pack(">Ii" if signed else ">II", count, value)
                    for count, value in runs))
        )  # fmt: skip
    if not all(track.keys):
        keys = [number for number, key in enumerate(track.keys, start=1) if key]
        parts.append(
            _full(b"stss", 0, struct.pack(">I", len(keys)),
                  *(struct.pack(">I", key) for key in keys))
        )  # fmt: skip
    groups: list[tuple[int, int]] = []  # (the first chunk of a kind, samples in each)
    for number, (_, _, count) in enumerate(track.chunks, start=1):
        if not groups or groups[-1][1] != count:
            groups.append((number, count))
    parts.append(
        _full(b"stsc", 0, struct.pack(">I", len(groups)),
              *(struct.pack(">III", first, count, 1) for first, count in groups))
    )  # fmt: skip
    parts.append(
        _full(b"stsz", 0, struct.pack(">II", 0, len(track.sizes)),
              *(struct.pack(">I", size) for size in track.sizes))
    )  # fmt: skip
    parts.append(
        _full(b"stco", 0, struct.pack(">I", len(places)),
              *(struct.pack(">I", place) for place in places))
    )  # fmt: skip
    return box(b"stbl", *parts)


def _lasting(data: bytes, header: Box, duration: int) -> bytes:
    """A header (``mvhd``, ``tkhd`` or ``mdhd``) saying how long its thing runs."""
    raw = bytearray(data[header.start : header.end])
    long = _version(data, header) == 1
    if header.kind == b"tkhd":  # two times, the track's number, four bytes kept back
        skip = 8 + 8 + 4 + 4 if long else 4 + 4 + 4 + 4
    else:  # two times, and how time is kept
        skip = 8 + 8 + 4 if long else 4 + 4 + 4
    struct.pack_into(">Q" if long else ">I", raw, header.body - header.start + 4 + skip, duration)
    return bytes(raw)


def _remade(data: bytes, parent: Box, changed: dict[bytes, bytes]) -> bytes:
    """A box with some of the boxes inside it replaced. One replaced by nothing is gone."""
    return box(parent.kind, *(changed.get(one.kind, data[one.start : one.end])
                              for one in boxes(data, parent.body, parent.end)))  # fmt: skip


def _edit(data: bytes, trak: Box, lasts: int) -> dict[bytes, bytes]:
    """A track's one edit, saying how long it plays. A file made in pieces leaves that
    unsaid, and some players then show nothing."""
    elst = child(data, trak, b"edts", b"elst")
    if elst is None:
        return {}
    if struct.unpack_from(">I", data, elst.body + 4)[0] != 1:
        return {b"edts": b""}  # more than one edit is more than is understood: play it straight
    raw = bytearray(data[elst.start : elst.end])
    long = _version(data, elst) == 1
    struct.pack_into(">Q" if long else ">I", raw, elst.body - elst.start + 8, lasts)
    return {b"edts": box(b"edts", bytes(raw))}


def defragment(data: bytes) -> bytes:
    """One ordinary MP4 from one made in pieces. Raises ``NotAClip`` for anything else."""
    try:
        return _defragment(data)
    except (struct.error, IndexError, OverflowError, ZeroDivisionError, MemoryError) as wrong:
        raise NotAClip(f"the recording could not be read ({type(wrong).__name__})") from None


def _defragment(data: bytes) -> bytes:
    top = boxes(data, 0, len(data))
    ftyp = next((b for b in top if b.kind == b"ftyp"), None)
    moov = next((b for b in top if b.kind == b"moov"), None)
    pieces = [b for b in top if b.kind == b"moof"]
    if ftyp is None or moov is None or not pieces:
        raise NotAClip("not a recording made in pieces")
    mvhd = child(data, moov, b"mvhd")
    if mvhd is None:
        raise NotAClip("the file does not say how it keeps time")
    scale = struct.unpack_from(">I", data, mvhd.body + (20 if _version(data, mvhd) else 12))[0]
    tracks = _tracks(data, moov)
    for piece in pieces:
        _piece(data, piece, tracks)
    kept = [track for track in tracks.values() if track.sizes]
    if not kept or not scale:
        raise NotAClip("the recording holds nothing")

    # A recording's pieces each name bytes of their own, so all they name is no more than
    # the file. Pieces that name the same bytes over and over would be joined into a file
    # many times the size of what was sent: said to be no clip before a byte is copied.
    if sum(chunk[1] for track in kept for chunk in track.chunks) > len(data):
        raise NotAClip("the pieces name more than the file holds")

    # Picture and sound go into the new file in the order the pieces had them.
    order = sorted((chunk[0], track.id, number)
                   for track in kept for number, chunk in enumerate(track.chunks))  # fmt: skip
    payload = bytearray()
    places: dict[int, list[int]] = {track.id: [0] * len(track.chunks) for track in kept}
    for where, track_id, number in order:
        places[track_id][number] = len(payload)
        payload += data[where : where + tracks[track_id].chunks[number][1]]

    def index(shift: int) -> bytes:
        longest, traks = 0, []
        for track in sorted(kept, key=lambda one: one.trak.start):
            trak = track.trak
            lasts = track.duration * scale // track.timescale
            longest = max(longest, lasts)
            tkhd = child(data, trak, b"tkhd")
            mdia = child(data, trak, b"mdia")
            mdhd = child(data, trak, b"mdia", b"mdhd")
            minf = child(data, trak, b"mdia", b"minf")
            stsd = child(data, trak, b"mdia", b"minf", b"stbl", b"stsd")
            if tkhd is None or mdia is None or mdhd is None or minf is None or stsd is None:
                raise NotAClip("a track has no description")
            spots = [shift + place for place in places[track.id]]
            table = _index(track, data[stsd.start : stsd.end], spots)
            inner = _remade(data, minf, {b"stbl": table})
            media = _remade(
                data, mdia, {b"mdhd": _lasting(data, mdhd, track.duration), b"minf": inner}
            )
            changed = {b"tkhd": _lasting(data, tkhd, lasts), b"mdia": media}
            traks.append(_remade(data, trak, {**changed, **_edit(data, trak, lasts)}))
        # Whatever else the opening piece held (a title, say) is kept. What said "more
        # pieces follow" is not, and neither is a track with nothing in it.
        rest = [data[b.start : b.end] for b in boxes(data, moov.body, moov.end)
                if b.kind not in (b"mvhd", b"trak", b"mvex")]  # fmt: skip
        return box(b"moov", _lasting(data, mvhd, longest), *traks, *rest)

    head = data[ftyp.start : ftyp.end]
    size = len(index(0))
    if len(head) + size + 8 + len(payload) >= 2**32:
        raise NotAClip("too large to be a clip")
    return head + index(len(head) + size + 8) + box(b"mdat", bytes(payload))
