"""The change log: how it is read, what an update says of it, and that every push is in it."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from paracosm.admin import changes
from paracosm.admin.cli import main

REPO = Path(__file__).resolve().parents[2]
LOG = REPO / "CHANGELOG.md"
# The commit the log was begun after. Every commit since is named in it, or is the commit
# that wrote the log's own line (and touches nothing else).
BEGAN_AFTER = "76fee141bce2b7ea257d377c6e2ee8111229e229"

SAMPLE = """# What changed

Words before the first day are no change, whatever they look like:

- `abcdef0` An example of a line.

## 20 December 2026

- `ccccccc` A third thing, which runs on
  to a second line.
- `bbbbbbb` `aaaaaab` A second thing.

## 19 December 2026

- `aaaaaaa` A first thing.

A paragraph under a day is no change.
  Nor is an indented line that follows one.
- nor is a line with no id
"""


def sample(tmp_path: Path, text: str = SAMPLE) -> Path:
    log = tmp_path / "CHANGELOG.md"
    log.write_text(text, encoding="utf-8")
    return log


# -- reading ------------------------------------------------------------------------------------


def test_the_log_is_read_newest_first_each_change_under_its_day(tmp_path: Path) -> None:
    listed = changes.read(sample(tmp_path))

    assert [(change.day, change.ids) for change in listed] == [
        ("20 December 2026", ("ccccccc",)),
        ("20 December 2026", ("bbbbbbb", "aaaaaab")),
        ("19 December 2026", ("aaaaaaa",)),
    ]
    assert listed[0].words == "A third thing, which runs on to a second line."
    assert listed[2].words == "A first thing."
    assert changes.newest(sample(tmp_path)) == "ccccccc"


def test_a_log_that_is_not_there_lists_nothing(tmp_path: Path) -> None:
    assert changes.read(tmp_path / "none.md") == []
    assert changes.newest(tmp_path / "none.md") == ""
    (tmp_path / "bytes.md").write_bytes(b"\xff\xfe\x00")
    assert changes.read(tmp_path / "bytes.md") == []


def test_what_came_after_a_commit_is_every_line_above_the_one_it_made(tmp_path: Path) -> None:
    listed = changes.read(sample(tmp_path))

    assert [c.ids[0] for c in changes.since(listed, "aaaaaaa") or []] == ["ccccccc", "bbbbbbb"]
    # A change two commits made is found by either, and by a whole id as well as a short one.
    assert [c.ids[0] for c in changes.since(listed, "aaaaaab") or []] == ["ccccccc"]
    assert [c.ids[0] for c in changes.since(listed, "bbbbbbb" + "0" * 33) or []] == ["ccccccc"]
    assert changes.since(listed, "ccccccc") == []


def test_a_commit_the_log_does_not_name_is_not_guessed_at(tmp_path: Path) -> None:
    listed = changes.read(sample(tmp_path))

    assert changes.since(listed, "1234567") is None
    assert changes.since(listed, "") is None
    # A few letters are no id: "aaaa" would otherwise be taken for the first of three.
    assert changes.since(listed, "aaaa") is None


def test_a_terminal_is_given_each_day_and_its_changes_with_the_commit_last(
    tmp_path: Path,
) -> None:
    lines = changes.tell(changes.read(sample(tmp_path)), width=40)

    assert lines == [
        "20 December 2026",
        "  - A third thing, which runs on to a",
        "    second line. (ccccccc)",
        "  - A second thing. (bbbbbbb)",
        "",
        "19 December 2026",
        "  - A first thing. (aaaaaaa)",
    ]


# -- what an update says --------------------------------------------------------------------------


def test_an_update_lists_what_the_machine_did_not_have(tmp_path: Path) -> None:
    lines = changes.new_to(sample(tmp_path), "aaaaaaa")

    assert lines[0] == "New since the version this machine had:"
    said = "\n".join(lines)
    assert "A third thing" in said and "A second thing" in said
    assert "A first thing" not in said


def test_an_update_with_nothing_new_says_nothing(tmp_path: Path) -> None:
    assert changes.new_to(sample(tmp_path), "ccccccc") == []
    assert changes.new_to(tmp_path / "none.md", "ccccccc") == []


def test_a_version_the_log_does_not_name_is_shown_the_newest_and_not_told_they_are_new(
    tmp_path: Path,
) -> None:
    for knew in ("1234567", ""):
        said = "\n".join(changes.new_to(sample(tmp_path), knew))

        assert "New since" not in said
        assert "may not be new" in said
        assert "A third thing" in said and "A first thing" in said


def test_a_long_list_stops_and_says_how_many_more_there_are(tmp_path: Path) -> None:
    many = "\n".join(f"- `{n:07x}` Change number {n}." for n in range(50, 0, -1))
    log = sample(tmp_path, f"# What changed\n\n## 20 December 2026\n\n{many}\n")

    lines = changes.new_to(log, f"{1:07x}")

    said = "\n".join(lines)
    assert "Change number 50." in said and f"Change number {50 - changes.AT_MOST + 1}." in said
    assert f"Change number {50 - changes.AT_MOST}." not in said
    assert lines[-1].startswith(f"...and {49 - changes.AT_MOST} before those.")


# -- the command ----------------------------------------------------------------------------------


def test_paracosm_changes_reads_the_log_beside_the_game(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(changes, "LOG_FILE", sample(tmp_path))

    assert main(["changes"]) == 0
    assert "A third thing" in capsys.readouterr().out

    assert main(["changes", "1"]) == 0
    out = capsys.readouterr().out
    assert "A third thing" in out and "A second thing" not in out
    assert "...and 2 before those: paracosm changes --all" in out

    assert main(["changes", "--since", "aaaaaaa"]) == 0
    out = capsys.readouterr().out
    assert "A second thing" in out and "A first thing" not in out

    assert main(["changes", "--since", "ccccccc"]) == 0
    assert capsys.readouterr().out.strip() == "Nothing has changed since then."

    assert main(["changes", "--since", "1234567"]) == 1
    assert "names no commit 1234567" in capsys.readouterr().err


def test_paracosm_changes_needs_no_settings_and_says_when_there_is_no_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(changes, "LOG_FILE", tmp_path / "none.md")

    # A settings file that cannot be read would stop any command that opened it.
    assert main(["--config", str(tmp_path / "no-such.toml"), "changes"]) == 1
    assert "no change log beside it" in capsys.readouterr().err


# -- the log itself ------------------------------------------------------------------------------


def test_the_real_log_is_in_order_and_every_line_under_a_day_is_a_whole_change() -> None:
    lines = LOG.read_text(encoding="utf-8").splitlines()
    days = [datetime.strptime(m.group(1), "%d %B %Y") for m in map(changes._DAY.match, lines) if m]

    assert days, "the log has no day in it"
    assert days == sorted(days, reverse=True), "the newest day is first"
    assert len(set(days)) == len(days), "a day is written once"

    listed = changes.read(LOG)
    under_a_day = lines[next(i for i, line in enumerate(lines) if changes._DAY.match(line)) :]
    dashes = [line for line in under_a_day if line.startswith("- ")]
    assert len(dashes) == len(listed), "a line that begins with a dash and no commit's id"
    for change in listed:
        assert re.search(r"[.)]$", change.words), f"not a whole sentence: {change.words[-40:]!r}"
        assert all(len(one) == 7 for one in change.ids), change.ids


def git(*words: str) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", "-C", str(REPO), *words],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def test_every_commit_since_the_log_began_is_in_it() -> None:
    since = git("log", "--no-merges", "--format=%H", f"{BEGAN_AFTER}..HEAD")
    if since is None:
        pytest.skip("not a checkout that reaches back to where the log began")
    listed = changes.read(LOG)

    missing = []
    for commit in since.split():
        touched = (git("show", "--name-only", "--format=", commit) or "").split()
        if touched == ["CHANGELOG.md"]:
            continue  # the commit that writes the line for the one before it
        if not any(change.made_by(commit) for change in listed):
            missing.append(commit[:7])
    assert not missing, f"CHANGELOG.md has no line for {', '.join(missing)}"


def test_every_commit_the_log_names_is_a_real_one() -> None:
    if (git("rev-parse", "--is-shallow-repository") or "").strip() != "false":
        pytest.skip("not a whole checkout")
    named = [one for change in changes.read(LOG) for one in change.ids]

    unknown = [one for one in named if git("cat-file", "-e", f"{one}^{{commit}}") is None]

    assert not unknown, f"CHANGELOG.md names commits that are not in the history: {unknown}"
