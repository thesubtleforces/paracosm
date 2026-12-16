"""A picture's size is read from its own first bytes, and a world opens only on some."""

from __future__ import annotations

import struct

from paracosm.media.shape import MOST_BYTES, opening_trouble, picture_size
from paracosm.paths import WORLDS_DIR


def jpeg(wide: int, high: int, padding: int = 0, kind: int = 0xC0) -> bytes:
    """A JPEG's opening, as a camera or a picture service writes it: an application block,
    a table, then the frame that says how big the picture is."""
    table = b"\xff\xdb\x00\x43" + b"\x00" * 65
    frame = bytes([0xFF, kind]) + b"\x00\x11\x08" + struct.pack(">HH", high, wide)
    return (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 9 + table + frame
            + b"\x00" * (12 + padding))  # fmt: skip


def png(wide: int, high: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", wide, high) + b"\x08\x02"


def webp(kind: bytes, body: bytes) -> bytes:
    return b"RIFF" + struct.pack("<I", 4 + len(kind) + 4 + len(body)) + b"WEBP" + kind + body


def test_the_size_of_each_kind_the_picture_service_makes_is_read() -> None:
    assert picture_size(jpeg(1360, 768)) == (1360, 768)
    assert picture_size(jpeg(1360, 768, kind=0xC2)) == (1360, 768)  # a progressive one
    assert picture_size(png(1920, 1080)) == (1920, 1080)
    extended = struct.pack("<I", 10) + b"\x00" * 4 + (1359).to_bytes(3, "little") + (
        767).to_bytes(3, "little")  # fmt: skip
    assert picture_size(webp(b"VP8X", extended)) == (1360, 768)
    lossy = struct.pack("<I", 30) + b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", 1360, 768)
    assert picture_size(webp(b"VP8 ", lossy)) == (1360, 768)
    bits = (1360 - 1) | ((768 - 1) << 14)
    lossless = struct.pack("<I", 30) + b"\x2f" + bits.to_bytes(4, "little")
    assert picture_size(webp(b"VP8L", lossless)) == (1360, 768)
    # The pictures the game ships say their own size.
    assert picture_size((WORLDS_DIR / "silent-bell" / "scene.jpg").read_bytes()) == (1360, 768)


def test_what_is_not_a_picture_has_no_size() -> None:
    for junk in (b"", b"\xff\xd8\xff", b"\xff\xd8\xff\xe0 words in place of a picture",
                 b"GIF89a" + b"\x00" * 40, b"RIFF\x00\x00\x00\x00WAVEfmt " + b"\x00" * 30,
                 jpeg(1360, 768)[:24]):  # fmt: skip
        assert picture_size(junk) is None
    # The marker 0xC4 is a table among the frames, and is not taken for one.
    table_only = b"\xff\xd8\xff\xc4\x00\x11" + b"\x00" * 15 + b"\xff\xd9"
    assert picture_size(table_only) is None


def test_a_world_opens_only_on_a_wide_picture_of_two_megabytes_or_less() -> None:
    assert opening_trouble(jpeg(1360, 768)) == ""  # 16 to 9
    assert opening_trouble(jpeg(1200, 800)) == ""  # one and a half times as wide: the least
    assert opening_trouble(jpeg(1600, 800)) == ""  # twice as wide: the most
    assert "has to be between" in opening_trouble(jpeg(768, 1360))  # tall
    assert "1024 by 768" in opening_trouble(jpeg(1024, 768))  # too square
    assert "has to be between" in opening_trouble(jpeg(2100, 900))  # too wide
    assert opening_trouble(b"") == "there is no picture"
    assert opening_trouble(b"not a picture at all") == "the picture's size cannot be read"
    big = jpeg(1360, 768, padding=MOST_BYTES)
    assert opening_trouble(big).startswith("the picture is 2.0 megabytes")
    assert opening_trouble(jpeg(1360, 768, padding=MOST_BYTES - 200)) == ""
