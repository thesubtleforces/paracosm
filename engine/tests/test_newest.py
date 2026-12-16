"""The game says when a newer version of it has been pushed than this machine has."""

from __future__ import annotations

import io
import re
import tarfile
from pathlib import Path

import pytest

from paracosm import paths
from paracosm.admin import newest
from paracosm.admin.cli import main
from paracosm.admin.newest import BRANCH, REPO, archive, behind, behind_words, commit_in
from paracosm.paths import ENGINE_ROOT

HERE = "a" * 40
NEWER = "b" * 40


def download(commit: str, pages: int = 40) -> bytes:
    """A download as GitHub makes one: its first lines say which commit it holds."""
    packed = io.BytesIO()
    with tarfile.open(
        fileobj=packed, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": commit}
    ) as tar:
        for number in range(pages):
            body = (f"page {number}\n" * 400).encode()
            item = tarfile.TarInfo(f"paracosm-main/docs/page-{number}.md")
            item.size = len(body)
            tar.addfile(item, io.BytesIO(body))
    return packed.getvalue()


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the game put in place by start.sh: its version is written beside it."""
    file = tmp_path / "VERSION"
    file.write_text(HERE + "\n")
    monkeypatch.setattr(paths, "VERSION_FILE", file)
    monkeypatch.delenv("PARACOSM_ARCHIVE", raising=False)
    return file


def test_a_downloads_first_bytes_say_which_commit_it_holds() -> None:
    whole = download(NEWER)
    assert len(whole) > 600  # it is read from the first of it, never the whole
    assert commit_in(whole[:600]) == NEWER
    assert commit_in(whole) == NEWER
    assert commit_in(b"") == "" and commit_in(b"<html>not found</html>") == ""
    assert commit_in(download("not a commit")[:600]) == ""


def test_it_is_fetched_from_where_start_sh_fetches_it() -> None:
    root = ENGINE_ROOT.parent
    for script in ("start.sh", "private-test.sh"):
        text = (root / script).read_text(encoding="utf-8")
        assert re.search(r'^REPO="\$\{PARACOSM_REPO:-(.+)\}"$', text, re.M).group(1) == REPO  # type: ignore[union-attr]
        assert re.search(r'^BRANCH="\$\{PARACOSM_BRANCH:-(.+)\}"$', text, re.M).group(1) == BRANCH  # type: ignore[union-attr]
    assert archive() == f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.tar.gz"


def test_a_copy_behind_the_newest_is_told_so_in_one_command(installed: Path) -> None:
    asked: list[tuple[str, float]] = []

    def fetch(url: str, timeout: float) -> bytes:
        asked.append((url, timeout))
        return download(NEWER)[:8192]

    assert behind(fetch=fetch) == (HERE, NEWER)
    assert asked == [(archive(), 4.0)]
    words = behind_words(HERE, NEWER)
    assert words == (
        "A newer version of the game has been pushed than the one on this machine "
        "(bbbbbbb; this is aaaaaaa). `paracosm update` brings the game and its pages up to date."
    )
    # The newest pushed is what is here: nothing is said.
    assert behind(fetch=lambda url, timeout: download(HERE)[:8192]) == ("", "")
    assert behind_words("", "") == ""


def test_nothing_is_said_when_it_cannot_be_known(
    installed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_connection(url: str, timeout: float) -> bytes:
        raise OSError("no route to host")

    assert behind(fetch=no_connection) == ("", "")
    assert behind(fetch=lambda url, timeout: b"<html>busy</html>") == ("", "")
    # A working copy, or one an older installer put in place: its version is not written
    # down, and nothing is asked of anyone.
    installed.unlink()
    asked: list[str] = []
    assert behind(fetch=lambda url, timeout: asked.append(url) or b"") == ("", "")  # type: ignore[func-returns-value]
    assert asked == []
    # Only a download over https is ever asked for.
    installed.write_text(HERE + "\n")
    monkeypatch.setenv("PARACOSM_ARCHIVE", "http://example.test/game.tar.gz")
    assert newest._first_bytes(archive(), 1.0) == b""


def test_the_makers_commands_say_it_first(
    installed: Path,
    tmp_path: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(newest, "_first_bytes", lambda url, timeout: download(NEWER)[:8192])
    config = tmp_path / "paracosm.toml"
    config.write_text('[access]\nmode = "open"\n')
    base = ["--config", str(config), "--home", str(home)]
    main([*base, "walks"])
    said = capsys.readouterr().out
    assert said.startswith("A newer version of the game has been pushed than the one on this")
    assert "`paracosm update` brings the game and its pages up to date." in said
    main([*base, "report", "--offline"])
    assert "NOT THE NEWEST" not in capsys.readouterr().out  # offline, nothing is asked
    main([*base, "report"])
    report = capsys.readouterr().out
    assert "code aaaaaaa\nNOT THE NEWEST: A newer version of the game has been pushed" in report
    # When this copy is the newest, none of them says a word about it.
    monkeypatch.setattr(newest, "_first_bytes", lambda url, timeout: download(HERE)[:8192])
    main([*base, "walks"])
    assert "newer version" not in capsys.readouterr().out
