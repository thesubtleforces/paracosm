"""How big a picture is, read from its own first bytes, and whether a world can open on it.

The world model takes its opening picture only inside limits of its maker's (Alibaba Cloud
Model Studio's reference for HappyOyster Adventure, and the reseller's kit, both read 15
December 2026): wider than tall by between 1.5 and 2.0, and no more than two megabytes
when it is handed over through the reseller. A picture outside them is refused only after
a scene has been started and is being paid for, so it is checked here first, for nothing.

Nothing is installed to read a picture: the three kinds the picture service makes say
their size in their first few hundred bytes.
"""

from __future__ import annotations

import struct

MOST_BYTES = 2 * 1024 * 1024
NARROWEST, WIDEST = 1.5, 2.0
# The markers that open a JPEG's frame, where its size is written. 0xC4, 0xC8 and 0xCC
# sit among them and are something else.
_FRAMES = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def _jpeg(data: bytes) -> tuple[int, int] | None:
    at = 2
    while at + 9 < len(data):
        if data[at] != 0xFF:
            at += 1
            continue
        mark = data[at + 1]
        if mark == 0xFF:  # padding before a marker
            at += 1
            continue
        if mark in (0x01, 0xD8) or 0xD0 <= mark <= 0xD7:  # markers with nothing after them
            at += 2
            continue
        if mark in _FRAMES:
            high, wide = struct.unpack(">HH", data[at + 5 : at + 9])
            return int(wide), int(high)
        if mark in (0xD9, 0xDA):  # the picture itself begins: there was no frame before it
            return None
        at += 2 + int(struct.unpack(">H", data[at + 2 : at + 4])[0])
    return None


def _webp(data: bytes) -> tuple[int, int] | None:
    kind = data[12:16]
    if kind == b"VP8X" and len(data) >= 30:
        wide = int.from_bytes(data[24:27], "little") + 1
        high = int.from_bytes(data[27:30], "little") + 1
        return wide, high
    if kind == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        wide, high = struct.unpack("<HH", data[26:30])
        return int(wide) & 0x3FFF, int(high) & 0x3FFF
    if kind == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def picture_size(data: bytes) -> tuple[int, int] | None:
    """A picture's width and height, or None when it is not a JPEG, a PNG or a WebP that
    says so."""
    if data[:3] == b"\xff\xd8\xff":
        return _jpeg(data)
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR" and len(data) >= 24:
        wide, high = struct.unpack(">II", data[16:24])
        return int(wide), int(high)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _webp(data)
    return None


def opening_trouble(data: bytes) -> str:
    """Why a world cannot open on this picture, in a few words, or "" when it can."""
    if not data:
        return "there is no picture"
    if len(data) > MOST_BYTES:
        return f"the picture is {len(data) / 1_048_576:.1f} megabytes, and two is the most"
    size = picture_size(data)
    if size is None or size[1] <= 0:
        return "the picture's size cannot be read"
    shape = size[0] / size[1]
    if not NARROWEST <= shape <= WIDEST:
        return (f"the picture is {size[0]} by {size[1]}, and it has to be between one and a "
                "half times and twice as wide as it is tall")  # fmt: skip
    return ""


__all__ = ["MOST_BYTES", "NARROWEST", "WIDEST", "opening_trouble", "picture_size"]
