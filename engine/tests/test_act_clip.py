"""A clip of a scene's act, as a browser recorded it, made into a file a chat plays.

The two recordings in ``tests/fixtures`` are real ones: made by Chromium 158 on 29
December 2026, with the browser's own recorder, of a drawn picture three seconds long,
one with a tone for its sound and one silent. They are what a scene's page hands over.
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from paracosm.media import act_clip
from paracosm.media.act_clip import MAX_BYTES, ActClip
from paracosm.media.mp4 import NotAClip, box, boxes, child

FIXTURES = Path(__file__).parent / "fixtures"
WITH_SOUND = (FIXTURES / "act-recorded-with-sound.mp4").read_bytes()
SILENT = (FIXTURES / "act-recorded-silent.mp4").read_bytes()


def kinds(data: bytes) -> list[bytes]:
    return [found.kind for found in boxes(data, 0, len(data))]


def test_a_browsers_recording_is_made_into_one_ordinary_file() -> None:
    # As it comes from the browser it is in pieces, each with an index of its own.
    assert b"moof" in kinds(WITH_SOUND) and b"moof" in kinds(SILENT)
    clip = act_clip.read(WITH_SOUND)
    assert kinds(clip.data) == [b"ftyp", b"moov", b"mdat"]
    assert (clip.wide, clip.high, clip.sound) == (640, 360, True)
    assert clip.seconds == pytest.approx(3.18, abs=0.05)
    assert clip.words == "3 seconds, 640 by 360, with sound"
    quiet = act_clip.read(SILENT)
    assert kinds(quiet.data) == [b"ftyp", b"moov", b"mdat"]
    assert (quiet.wide, quiet.high, quiet.sound) == (640, 360, False)
    assert quiet.words == "3 seconds, 640 by 360, no sound"
    # Nothing is encoded again: the pictures and the sound are the browser's own bytes.
    assert abs(len(clip.data) - len(WITH_SOUND)) < 2048


def test_a_recording_that_is_one_ordinary_file_already_is_taken_as_it_is() -> None:
    whole = act_clip.read(WITH_SOUND).data
    again = act_clip.read(whole)
    assert again.data == whole and again.words == "3 seconds, 640 by 360, with sound"


def swapped(data: bytes, old: bytes, new: bytes) -> bytes:
    assert data.count(old) >= 1 and len(old) == len(new)
    return data.replace(old, new)


def test_only_a_picture_a_chat_plays_is_a_clip() -> None:
    # The same file, said to hold another kind of picture: a phone's chat app would show
    # a grey box for it.
    with pytest.raises(NotAClip, match="a chat does not play"):
        act_clip.read(swapped(SILENT, b"avc1", b"vp09"))
    # Or sound of a kind nobody plays.
    with pytest.raises(NotAClip, match="a chat does not play"):
        act_clip.read(swapped(WITH_SOUND, b"Opus", b"zzzz"))
    # Sound alone is no clip of an act.
    whole = act_clip.read(WITH_SOUND).data
    with pytest.raises(NotAClip, match="no picture"):
        act_clip.read(swapped(whole, b"avc1", b"mp4a"))


def retimed(data: bytes, seconds: float) -> bytes:
    """The same ordinary file, saying it lasts another length."""
    moov = next(found for found in boxes(data, 0, len(data)) if found.kind == b"moov")
    mvhd = child(data, moov, b"mvhd")
    assert mvhd is not None
    long = data[mvhd.body] == 1
    at = mvhd.body + (20 if long else 12)
    scale = struct.unpack_from(">I", data, at)[0]
    made = bytearray(data)
    struct.pack_into(">Q" if long else ">I", made, at + 4, int(seconds * scale))
    return bytes(made)


def with_short_times(data: bytes) -> bytes:
    """The same ordinary file with its length written the older, shorter way, as some
    recorders write it. (Only what says how long it is is rewritten: it is for reading
    that, and would not play.)"""
    moov = next(found for found in boxes(data, 0, len(data)) if found.kind == b"moov")
    mvhd = child(data, moov, b"mvhd")
    assert mvhd is not None and data[mvhd.body] == 1
    scale, lasts = struct.unpack_from(">IQ", data, mvhd.body + 20)
    short = box(
        b"mvhd", struct.pack(">IIIII", 0, 0, 0, scale, lasts), data[mvhd.body + 32 : mvhd.end]
    )
    inside = data[moov.body : mvhd.start] + short + data[mvhd.end : moov.end]
    return data[: moov.start] + box(b"moov", inside) + data[moov.end :]


def test_a_clip_is_the_length_of_an_act_and_no_other() -> None:
    whole = act_clip.read(WITH_SOUND).data
    assert act_clip.read(retimed(whole, 20.0)).seconds == pytest.approx(20.0)
    assert act_clip.read(retimed(whole, 90.0)).seconds == pytest.approx(90.0)
    assert act_clip.read(retimed(whole, 1.0)).seconds == pytest.approx(1.0)
    for other in (0.0, 0.9, 90.5, 3600.0):
        with pytest.raises(NotAClip, match="not the length"):
            act_clip.read(retimed(whole, other))
    # Its length is read whichever way the file writes it down.
    older = with_short_times(whole)
    assert act_clip.read(older).seconds == pytest.approx(3.18, abs=0.05)
    assert act_clip.read(retimed(older, 12.0)).seconds == pytest.approx(12.0)
    with pytest.raises(NotAClip, match="not the length"):
        act_clip.read(retimed(older, 600.0))


def test_what_is_not_a_recording_is_turned_away_whatever_it_is() -> None:
    for other in (b"", b"not a video at all", b"\x00" * 64, WITH_SOUND[:900], WITH_SOUND[100:],
                  b"<html><body>video</body></html>", SILENT[: len(SILENT) // 2]):  # fmt: skip
        with pytest.raises(NotAClip):
            act_clip.read(other)
    # More than a clip of an act can be is not read at all.
    with pytest.raises(NotAClip, match="more than a clip"):
        act_clip.read(WITH_SOUND + b"\x00" * (MAX_BYTES - len(WITH_SOUND) + 1))
    # An ordinary file cut short, or with a track that says nothing of itself.
    whole = act_clip.read(SILENT).data
    with pytest.raises(NotAClip):
        act_clip.read(swapped(whole, b"stsd", b"free"))
    with pytest.raises(NotAClip):
        act_clip.read(swapped(whole, b"mvhd", b"free"))
    with pytest.raises(NotAClip):
        act_clip.read(swapped(whole, b"tkhd", b"free"))


def test_a_clip_says_what_it_is_in_words() -> None:
    clip = ActClip(b"", 19.6, 1280, 720, False)
    assert clip.words == "20 seconds, 1280 by 720, no sound"


def timed(data: bytes, scale: int, lasts: int) -> bytes:
    """The same ordinary file, with the rate of its clock and its length as given."""
    moov = next(found for found in boxes(data, 0, len(data)) if found.kind == b"moov")
    mvhd = child(data, moov, b"mvhd")
    assert mvhd is not None
    long = data[mvhd.body] == 1
    made = bytearray(data)
    struct.pack_into(">IQ" if long else ">II", made, mvhd.body + (20 if long else 12), scale, lasts)
    return bytes(made)


def test_a_file_whose_clock_does_not_run_is_no_clip() -> None:
    whole = act_clip.read(SILENT).data
    assert act_clip.read(timed(whole, 1000, 5000)).seconds == 5.0
    # Five of nothing is no length at all.
    with pytest.raises(NotAClip, match="not the length"):
        act_clip.read(timed(whole, 0, 5))


def test_a_file_cut_short_where_it_describes_itself_is_no_clip() -> None:
    start = box(b"ftyp", b"isom" + bytes(4)) + box(b"mdat", bytes(16))
    # Its header ends before it has said how long it lasts.
    with pytest.raises(NotAClip, match="could not be read"):
        act_clip.read(start + box(b"moov", box(b"mvhd", bytes(4))))
    # Or before it has said anything.
    with pytest.raises(NotAClip, match="could not be read"):
        act_clip.read(start + box(b"moov", box(b"mvhd", b"")))
