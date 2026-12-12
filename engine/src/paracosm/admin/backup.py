"""Backups that have been restored, not just made.

One archive holds a copy of everything the game cannot make again: the main database,
every table's own database and the starter worlds' hidden plans. Each database is copied
through SQLite's online backup, so an archive taken while the bot is running is still a
whole, readable database and not a torn file.

Tables are copied first and the main database last. Whatever the main database then
names, the archive has; a table that appeared in between is simply a table that began
after the backup. Restoring an archive is like starting after a crash: any turn caught
half-way is picked up where it stopped.

``nightly`` is the whole routine: make an archive, check that it can be read back,
encrypt it with ``age`` to a key this machine does not hold, hand it to the command that
ships it off the box, and prune what is too old to keep. Once encrypted, an archive
cannot be read here at all. That is the point of it, and it is why the check comes first.
"""

from __future__ import annotations

import calendar
import hashlib
import io
import json
import secrets
import shutil
import sqlite3
import subprocess
import tarfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from paracosm import __version__
from paracosm.clock import Clock, SystemClock

MANIFEST = "manifest.json"
PREFIX = "paracosm-"
SUFFIX = ".tar.gz"
ENCRYPTED = ".age"
KEEP_DAYS = 30  # what the privacy policy promises: backups age out within 30 days
KEEP_AT_LEAST = 3  # however old, the newest few are never pruned
DATABASES = ("main.db", "table.db")


class BackupError(Exception):
    pass


@dataclass
class Report:
    """What an archive holds, and whether it could be read back."""

    archive: Path
    made_at: float = 0.0
    files: int = 0
    bytes: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_database(source: Path, target: Path) -> None:
    """A whole, consistent copy of a database that may be in use right now."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(source, timeout=30.0)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
            # The copy stands alone: no write-ahead log travels with it.
            dst.execute("PRAGMA journal_mode=DELETE")
        finally:
            dst.close()
    finally:
        src.close()


def _count(db: Path, sql: str) -> int:
    conn = sqlite3.connect(db)
    try:
        return int(conn.execute(sql).fetchone()[0] or 0)
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def _counts(root: Path) -> dict[str, int]:
    """A few numbers that say whether a copy is the size of the thing it copies."""
    main = root / "main.db"
    tables = sorted((root / "tables").glob("*/table.db")) if (root / "tables").is_dir() else []
    return {
        "players": _count(main, "SELECT COUNT(*) FROM players") if main.exists() else 0,
        "tables": len(tables),
        "campaigns": sum(_count(t, "SELECT COUNT(*) FROM campaigns") for t in tables),
        "turns": sum(_count(t, "SELECT COUNT(*) FROM turns") for t in tables),
        "ledger_rows": _count(main, "SELECT COUNT(*) FROM usage_ledger") if main.exists() else 0,
    }


def live_counts(home: Path) -> dict[str, int]:
    return _counts(Path(home))


def make_backup(home: Path, dest: Path, clock: Clock | None = None) -> Path:
    """Write one archive of the data folder into ``dest`` and return its path."""
    clock = clock or SystemClock()
    home, dest = Path(home), Path(dest)
    if not (home / "main.db").exists():
        raise BackupError(f"no main database under {home}")
    dest.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(clock.now()))
    stage = dest / f".staging-{stamp}-{secrets.token_hex(4)}"
    stage.mkdir()
    try:
        tables = home / "tables"
        if tables.is_dir():
            for folder in sorted(tables.iterdir()):
                if (folder / "table.db").exists() and not folder.is_symlink():
                    _copy_database(folder / "table.db", stage / "tables" / folder.name / "table.db")
        worlds = home / "worlds"
        if worlds.is_dir():
            for path in sorted(worlds.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    target = stage / "worlds" / path.relative_to(worlds)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
        _copy_database(home / "main.db", stage / "main.db")  # last: see the module note

        files = {
            str(path.relative_to(stage)): {"sha256": _sha256(path), "bytes": path.stat().st_size}
            for path in sorted(stage.rglob("*"))
            if path.is_file()
        }
        manifest = {
            "made_at": clock.now(),
            "engine": __version__,
            "counts": _counts(stage),
            "files": files,
        }
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True))
        archive = dest / f"{PREFIX}{stamp}{SUFFIX}"
        partial = archive.with_name(archive.name + ".partial")
        with tarfile.open(partial, "w:gz") as tar:
            tar.add(stage / MANIFEST, arcname=MANIFEST)
            for name in files:
                tar.add(stage / name, arcname=name)
        partial.replace(archive)  # an archive with its final name is always a whole one
        return archive
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _unpack(tar: tarfile.TarFile, into: Path) -> set[str]:
    members = tar.getmembers()
    names = {m.name for m in members}
    if MANIFEST not in names:
        raise BackupError("the archive has no manifest")
    for member in members:
        target = (into / member.name).resolve()
        if not member.isfile() or (into != target and into not in target.parents):
            raise BackupError(
                f"the archive holds something that is not a plain file: {member.name}"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        source = tar.extractfile(member)
        assert source is not None
        with open(target, "wb") as out:
            shutil.copyfileobj(source, out)
    return names


def _extract(archive: Path, into: Path) -> dict[str, Any]:
    """Unpack an archive, taking nothing on trust: only plain files, only inside ``into``,
    and only if every one matches the checksum the manifest gives for it."""
    into = into.resolve()
    try:
        with tarfile.open(archive, "r:gz") as tar:
            names = _unpack(tar, into)
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise BackupError(f"cannot unpack {archive.name}: {exc}") from exc
    try:
        manifest = json.loads((into / MANIFEST).read_text())
        listed: dict[str, dict[str, Any]] = dict(manifest["files"])
    except (ValueError, KeyError, TypeError) as exc:
        raise BackupError("the manifest cannot be read") from exc
    for name, facts in listed.items():
        path = into / name
        if not path.is_file() or _sha256(path) != facts.get("sha256"):
            raise BackupError(f"{name} is missing or does not match its checksum")
    extra = names - set(listed) - {MANIFEST}
    if extra:
        raise BackupError(
            f"the archive holds files its manifest does not list: {sorted(extra)[:3]}"
        )
    return dict(manifest)


def _integrity(db: Path) -> str | None:
    conn = sqlite3.connect(db)
    try:
        result = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
    except sqlite3.Error as exc:
        return f"{db.name}: {exc}"
    finally:
        conn.close()
    return None if result == "ok" else f"{db.name}: {result}"


def _inspect(root: Path, manifest: dict[str, Any], report: Report) -> None:
    report.made_at = float(manifest.get("made_at", 0.0))
    files: dict[str, dict[str, Any]] = dict(manifest.get("files", {}))
    report.files = len(files)
    report.bytes = sum(int(f.get("bytes", 0)) for f in files.values())
    for name in files:
        if Path(name).name in DATABASES:
            problem = _integrity(root / name)
            if problem:
                report.problems.append(problem)
    report.counts = _counts(root)
    if report.counts != manifest.get("counts"):
        report.problems.append("what was restored does not match what the manifest counted")


def verify_backup(archive: Path, scratch: Path | None = None) -> Report:
    """Unpack an archive somewhere out of the way and check that every database in it
    opens, is whole and holds what its manifest says. Leaves nothing behind."""
    archive = Path(archive)
    report = Report(archive=archive)
    base = Path(scratch) if scratch is not None else archive.parent
    stage = base / f".verify-{secrets.token_hex(4)}"
    stage.mkdir(parents=True)
    try:
        _inspect(stage, _extract(archive, stage), report)
    except BackupError as exc:
        report.problems.append(str(exc))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return report


def restore_backup(archive: Path, home: Path, *, force: bool = False) -> Report:
    """Put an archive's contents in place as the data folder.

    A data folder that already holds a game is not overwritten unless ``force`` is given,
    and then it is moved aside, not deleted. Nothing is put in place until the whole
    archive has been unpacked and checked.
    """
    archive, home = Path(archive), Path(home)
    report = Report(archive=archive)
    occupied = home.exists() and any(home.iterdir())
    if occupied and not force:
        raise BackupError(f"{home} is not empty; restore somewhere else, or pass --force")
    home.parent.mkdir(parents=True, exist_ok=True)
    stage = home.parent / f".restore-{secrets.token_hex(4)}"
    stage.mkdir()
    try:
        _inspect(stage, _extract(archive, stage), report)
        if not report.ok:
            raise BackupError("; ".join(report.problems))
        (stage / MANIFEST).unlink()
        if occupied:
            aside = home.with_name(f"{home.name}.before-restore-{secrets.token_hex(3)}")
            home.replace(aside)
        elif home.exists():
            home.rmdir()
        stage.replace(home)
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    return report


def _is_archive(path: Path) -> bool:
    return path.name.startswith(PREFIX) and path.name.endswith((SUFFIX, SUFFIX + ENCRYPTED))


def list_backups(dest: Path) -> list[Path]:
    """Finished archives in a folder, plain or encrypted, newest first."""
    dest = Path(dest)
    if not dest.is_dir():
        return []
    return sorted((p for p in dest.iterdir() if _is_archive(p)), key=lambda p: p.name, reverse=True)


def made_at(archive: Path) -> float | None:
    """When an archive was made, read from its name. None if it is not one of ours."""
    stamp = archive.name[len(PREFIX) :].split(".", 1)[0]
    try:
        return float(calendar.timegm(time.strptime(stamp, "%Y%m%dT%H%M%SZ")))
    except ValueError:
        return None


def prune_backups(dest: Path, clock: Clock | None = None, keep_days: int = KEEP_DAYS) -> list[Path]:
    """Delete archives older than the policy allows, always keeping the newest few."""
    clock = clock or SystemClock()
    cutoff = clock.now() - keep_days * 86_400
    removed = []
    for archive in list_backups(dest)[KEEP_AT_LEAST:]:
        when = made_at(archive)
        if when is not None and when < cutoff:
            archive.unlink()
            removed.append(archive)
    for leftover in Path(dest).glob(".staging-*"):
        shutil.rmtree(leftover, ignore_errors=True)  # a backup that was interrupted
    return removed


def encrypt(archive: Path, recipient: str, age: str = "age") -> Path:
    """Encrypt an archive to a public key and delete the plain copy.

    The matching private key is kept somewhere else, so nothing on this machine, and
    nobody who takes it, can read the result.
    """
    out = archive.with_name(archive.name + ENCRYPTED)
    partial = out.with_name(out.name + ".partial")
    try:
        subprocess.run(
            [age, "-r", recipient, "-o", str(partial), str(archive)],
            check=True, timeout=1800, capture_output=True,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        partial.unlink(missing_ok=True)
        raise BackupError(f"could not encrypt the backup with {age}: {exc}") from exc
    partial.replace(out)
    archive.unlink()
    return out


def ship(archive: Path, command: Sequence[str]) -> None:
    """Hand an archive to the command that copies it off this machine. ``{file}`` in the
    command stands for the archive. The command is run as given, without a shell."""
    args = [str(part).replace("{file}", str(archive)) for part in command]
    try:
        subprocess.run(args, check=True, timeout=3600, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BackupError(f"could not ship the backup off this machine: {exc}") from exc


def nightly(
    home: Path,
    dest: Path,
    clock: Clock | None = None,
    *,
    recipient: str = "",
    ship_command: Sequence[str] = (),
    age: str = "age",
) -> Path:
    """Make, check, encrypt, ship and prune. Returns the archive that was kept."""
    archive = make_backup(home, dest, clock)
    report = verify_backup(archive)
    if not report.ok:
        archive.rename(archive.with_name(archive.name + ".bad"))
        raise BackupError("the new backup could not be read back: " + "; ".join(report.problems))
    if recipient:
        archive = encrypt(archive, recipient, age)
    if ship_command:
        ship(archive, ship_command)
    prune_backups(dest, clock)
    return archive


def describe(report: Report) -> str:
    out = io.StringIO()
    when = (
        time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(report.made_at)) if report.made_at else "?"
    )
    out.write(f"{report.archive.name}: made {when}, {report.files} files, {report.bytes:,} bytes\n")
    out.write("  " + ", ".join(f"{k} {v}" for k, v in report.counts.items()) + "\n")
    for problem in report.problems:
        out.write(f"  PROBLEM: {problem}\n")
    out.write("  whole and readable\n" if report.ok else "  NOT usable\n")
    return out.getvalue()
