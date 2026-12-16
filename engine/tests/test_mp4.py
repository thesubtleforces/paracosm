"""A recording made in pieces, rewritten as one ordinary MP4.

The recording here is two seconds of a test pattern and a tone, made with ffmpeg the way
the video vendor's recordings are laid out: an opening piece, then five pieces of picture
and sound, with pictures that are shown out of the order they are stored in. The real
thing, twenty seconds from the vendor, was checked by hand the same way (see
``docs/research/2026-12-14-step-inside.md``).
"""

from __future__ import annotations

import random
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from paracosm.media.mp4 import Box, NotAClip, box, boxes, child, defragment

PIECES = (Path(__file__).parent / "fixtures" / "clip-in-pieces.mp4").read_bytes()


def top(data: bytes) -> list[Box]:
    return boxes(data, 0, len(data))


def inside(data: bytes, kind: bytes) -> list[bytes]:
    return [data[b.body : b.end] for b in top(data) if b.kind == kind]


def numbers(data: bytes, table: Box, kind: bytes, skip: int, width: int = 1) -> list[int]:
    """The list of whole numbers one box of a track's index holds."""
    one = child(data, table, kind)
    assert one is not None, kind
    count = struct.unpack_from(">I", data, one.body + skip)[0]
    return list(struct.unpack_from(f">{count * width}I", data, one.body + skip + 4))


def tracks(data: bytes) -> list[dict[str, list[int]]]:
    """What an ordinary MP4's index says of each track: the length of every sample, where
    each run of them begins, how many are in each run, and how long each lasts."""
    moov = next(b for b in top(data) if b.kind == b"moov")
    found = []
    for trak in (b for b in boxes(data, moov.body, moov.end) if b.kind == b"trak"):
        table = child(data, trak, b"mdia", b"minf", b"stbl")
        assert table is not None
        times = numbers(data, table, b"stts", 4, 2)
        found.append(
            {
                "sizes": numbers(data, table, b"stsz", 8),
                "places": numbers(data, table, b"stco", 4),
                "runs": numbers(data, table, b"stsc", 4, 3),
                "ticks": [sum(times[i] * times[i + 1] for i in range(0, len(times), 2))],
            }
        )
    return found


def test_the_fixture_is_a_recording_in_pieces() -> None:
    kinds = [b.kind for b in top(PIECES)]
    assert kinds[:2] == [b"ftyp", b"moov"] and kinds.count(b"moof") == 5
    assert b"mvex" in PIECES


def test_one_index_at_the_front_and_nothing_left_of_the_pieces() -> None:
    whole = defragment(PIECES)

    kinds = [b.kind for b in top(whole)]
    assert kinds == [b"ftyp", b"moov", b"mdat"]  # the index comes before what it indexes
    assert b"moof" not in kinds and b"mvex" not in whole and b"trex" not in whole
    assert len(tracks(whole)) == 2


def test_every_byte_of_picture_and_sound_is_kept_in_its_order() -> None:
    whole = defragment(PIECES)

    assert inside(whole, b"mdat")[0] == b"".join(inside(PIECES, b"mdat"))


def test_the_index_points_at_every_sample_and_at_nothing_else() -> None:
    whole = defragment(PIECES)
    mdat = next(b for b in top(whole) if b.kind == b"mdat")
    covered = []
    for track in tracks(whole):
        sizes, places, runs = track["sizes"], track["places"], track["runs"]
        # Each run of samples, as (the first run of its kind, samples in each).
        per_run = []
        for at in range(0, len(runs), 3):
            first = runs[at]
            until = runs[at + 3] if at + 3 < len(runs) else len(places) + 1
            per_run += [runs[at + 1]] * (until - first)
        assert len(per_run) == len(places) and sum(per_run) == len(sizes)
        taken = 0
        for place, count in zip(places, per_run, strict=True):
            length = sum(sizes[taken : taken + count])
            taken += count
            assert mdat.body <= place and place + length <= mdat.end
            covered.append((place, place + length))
    covered.sort()
    assert covered[0][0] == mdat.body and covered[-1][1] == mdat.end
    assert all(
        a[1] == b[0] for a, b in zip(covered, covered[1:], strict=False)
    )  # no gap, no overlap


def test_it_runs_as_long_as_it_did_and_keeps_pictures_shown_out_of_order() -> None:
    whole = defragment(PIECES)

    video, sound = tracks(whole)
    assert len(video["sizes"]) == 20 and video["ticks"] == [20 * 1024]  # ten a second, two seconds
    assert len(sound["sizes"]) == 45
    assert b"ctts" in whole  # when each picture is shown, where that is not when it is stored
    assert b"stss" in whole  # which pictures stand by themselves


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg here to decode with")
def test_it_decodes_to_the_same_pictures_and_the_same_sound(tmp_path: Path) -> None:
    (tmp_path / "pieces.mp4").write_bytes(PIECES)
    (tmp_path / "whole.mp4").write_bytes(defragment(PIECES))

    def decoded(name: str, stream: str) -> str:
        done = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(tmp_path / name), "-map", f"0:{stream}",
             "-f", "md5", "-"],
            capture_output=True, text=True, check=False, timeout=60,
        )  # fmt: skip
        assert done.returncode == 0 and not done.stderr.strip(), done.stderr
        return done.stdout.strip()

    for stream in ("v", "a"):
        assert decoded("whole.mp4", stream) == decoded("pieces.mp4", stream) != ""


def test_what_is_not_a_recording_in_pieces_is_said_to_be_so() -> None:
    whole = defragment(PIECES)
    for wrong in (b"", b"\xff\xd8\xff\xe0 a picture", PIECES[: len(PIECES) // 2] + b"\x00" * 7,
                  whole, PIECES[: PIECES.index(b"moof") - 4]):  # fmt: skip
        with pytest.raises(NotAClip):
            defragment(wrong)


def test_pieces_that_name_the_same_bytes_over_and_over_are_refused_before_any_are_copied() -> None:
    """Each piece may name any bytes that are in the file. Two thousand small pieces that
    all name the same four thousand were joined into eight megabytes from a file of a
    hundred and fifty thousand bytes, and more of them into as much as would be asked for."""
    target = len(PIECES) - 4000

    def naming(at: int, size: int) -> bytes:
        # One piece, of the first track, with one sample: where it is and how long.
        told = struct.pack(">IIiI", 0x000201, 1, target - at, size)
        named = box(b"tfhd", struct.pack(">II", 0x020000, 1))
        return box(b"moof", box(b"mfhd", struct.pack(">II", 0, 1)),
                   box(b"traf", named, box(b"trun", told)))  # fmt: skip

    one = len(naming(0, 4000))
    crafted = PIECES + b"".join(naming(len(PIECES) + n * one, 4000) for n in range(2000))
    assert len(crafted) < 160_000 < 2000 * 4000

    with pytest.raises(NotAClip, match="name more than the file holds"):
        defragment(crafted)
    # One such piece, naming a little, is only an odd recording: it is rewritten.
    odd = PIECES + naming(len(PIECES), 40)
    assert top(defragment(odd))[-1].kind == b"mdat"


def test_a_damaged_recording_is_refused_or_rewritten_and_never_anything_else() -> None:
    """Whatever the vendor's storage hands back, the worst that happens is a clip made
    another way."""
    rng = random.Random(1214)
    for _ in range(400):
        damaged = bytearray(PIECES)
        for _ in range(rng.choice((1, 1, 2, 5))):
            damaged[rng.randrange(len(damaged))] = rng.randrange(256)
        if rng.random() < 0.2:
            del damaged[rng.randrange(len(damaged)) :]
        try:
            made = defragment(bytes(damaged))
        except NotAClip:
            continue
        assert made[4:8] == b"ftyp" and len(made) < 4 * len(PIECES)
