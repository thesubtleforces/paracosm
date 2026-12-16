"""Changing one setting from the command line, so that nobody edits a file by hand.

    paracosm set legal.terms_version 2027-01
    paracosm set access.mode open

The settings file keeps its comments and its order: one line changes. The new file is
checked before it replaces the old one, and the old one is kept beside it so that a
change the game will not start with can be put back.

This module touches the settings file and nothing else. It never opens the game's
database, because the short command runs it as the administrator when the file is the
administrator's, and the database must stay the service's own.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

from paracosm.config import ConfigError, build_config

EXAMPLE = Path(__file__).resolve().parents[3] / "config" / "paracosm.example.toml"
BEFORE = ".before"  # the file as it was, kept beside the new one
KEY = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$")
SECTION = re.compile(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*(#.*)?$")
ASSIGN = re.compile(r"^(\s*)(#\s*)?([A-Za-z0-9_-]+)\s*=(.*)$")
# Keys belong in the keys file, which only the service can read. Never here.
SECRET_WORDS = ("token", "secret", "password", "api_key", "apikey", "private")


class Refused(Exception):
    """The change was not made, and the words say why."""


def known(example: str | None = None) -> dict[str, str]:
    """Every setting the game knows, from the example file: name -> what it is for."""
    text = example if example is not None else EXAMPLE.read_text(encoding="utf-8")
    found: dict[str, str] = {}
    section = ""
    for line in text.splitlines():
        header = SECTION.match(line)
        if header:
            section = header.group(1)
            continue
        assign = ASSIGN.match(line)
        if not assign:
            continue
        name = assign.group(3)
        _, comment = _split_comment(assign.group(4))
        found[f"{section}.{name}" if section else name] = comment.lstrip("# ").strip()
    return found


def _split_comment(rest: str) -> tuple[str, str]:
    """A line's value and its trailing comment. A ``#`` inside quotes is part of the value."""
    quote = ""
    escaped = False
    for index, ch in enumerate(rest):
        if escaped:
            escaped = False
        elif quote == '"' and ch == "\\":
            escaped = True
        elif quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return rest[:index].rstrip(), rest[index:]
    return rest.rstrip(), ""


def render(raw: str) -> str:
    """What was typed, as a value in the file. ``true``, ``42``, ``0.3`` and ``["a"]`` are
    what they look like; anything else is words."""
    raw = raw.strip()
    try:
        value = tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return json.dumps(raw, ensure_ascii=False)  # a TOML basic string reads the same
    if isinstance(value, dict):
        raise Refused("one setting at a time: a table cannot be set in one go")
    return raw


def change(text: str, key: str, raw: str) -> str:
    """The settings text with one setting changed. Everything else is left as it was."""
    if not KEY.fullmatch(key):
        raise Refused(f"{key!r} is not a setting's name. They look like legal.seller")
    if any(word in key for word in SECRET_WORDS):
        raise Refused("keys do not go in the settings file: they live in the keys file, "
                      "which only the game can read")  # fmt: skip
    section, _, name = key.rpartition(".")
    value = render(raw)
    lines = text.splitlines()
    start, end = 0, len(lines)
    if section:
        heads = [i for i, line in enumerate(lines)
                 if (m := SECTION.match(line)) and m.group(1) == section]  # fmt: skip
        if not heads:
            tail = [] if not lines or not lines[-1].strip() else [""]
            return "\n".join([*lines, *tail, f"[{section}]", f"{name} = {value}"]) + "\n"
        start = heads[0] + 1
    following = [i for i in range(start, len(lines)) if SECTION.match(lines[i])]
    if following:
        end = following[0]
    spot: int | None = None
    for index in range(start, end):
        assign = ASSIGN.match(lines[index])
        if assign and assign.group(3) == name:
            if not assign.group(2):  # the setting itself, not a commented example of it
                spot = index
                break
            if spot is None:
                spot = index
    if spot is not None:
        assign = ASSIGN.match(lines[spot])
        assert assign is not None
        _, comment = _split_comment(assign.group(4))
        lines[spot] = f"{assign.group(1)}{name} = {value}" + (f"  {comment}" if comment else "")
    else:
        while end > start and not lines[end - 1].strip():
            end -= 1  # above the blank lines that close the section
        lines.insert(end, f"{name} = {value}")
    return "\n".join(lines) + "\n"


def check(text: str) -> dict[str, Any]:
    """Refuse settings the game could not start with."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"that would leave the file unreadable: {exc}") from None
    try:
        build_config(raw)
    except (ConfigError, ValueError, TypeError) as exc:
        raise Refused(str(exc)) from None
    return raw


def read(path: Path, key: str) -> Any:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    section, _, name = key.rpartition(".")
    holder = raw.get(section, {}) if section else raw
    return holder.get(name) if isinstance(holder, dict) else None


def apply(path: Path, key: str, raw: str, *, new: bool = False) -> str:
    """Change one setting in the file at ``path``. Returns the line as it now reads."""
    if not KEY.fullmatch(key):
        raise Refused(f"{key!r} is not a setting's name. They look like legal.seller")
    if not new and key not in known():
        close = sorted(k for k in known() if k.split(".")[-1] == key.split(".")[-1])
        hint = f" Did you mean {close[0]}?" if close else ""
        raise Refused(f"the game has no setting called {key}.{hint} `paracosm set` lists them")
    before = path.read_text(encoding="utf-8")
    after = change(before, key, raw)
    check(after)
    kept = path.with_name(path.name + BEFORE)
    shutil.copy2(path, kept)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(after, encoding="utf-8")
    was = path.stat()
    os.chmod(partial, was.st_mode & 0o777)
    try:
        os.chown(partial, was.st_uid, was.st_gid)
        os.chown(kept, was.st_uid, was.st_gid)
    except PermissionError:
        pass  # the file is the caller's own: it already has the right owner
    partial.replace(path)
    section, _, name = key.rpartition(".")
    return f"{name} = {render(raw)}" + (f"   (under [{section}])" if section else "")


def put_back(path: Path) -> bool:
    """Undo the last change, if the file from before it is still there."""
    kept = path.with_name(path.name + BEFORE)
    if not kept.exists():
        return False
    kept.replace(path)
    return True


def listing(path: Path | None) -> str:
    """Every setting, what it is for, and what it is set to here."""
    here: dict[str, Any] = {}
    if path is not None and path.exists():
        here = tomllib.loads(path.read_text(encoding="utf-8"))
    lines = ["Every setting, and what it is here. Change one with: paracosm set <name> <value>", ""]
    for key, about in known().items():
        section, _, name = key.rpartition(".")
        holder = here.get(section, {}) if section else here
        value = holder.get(name) if isinstance(holder, dict) else None
        shown = "" if value is None else json.dumps(value, ensure_ascii=False)
        lines.append(f"  {key:<28} {shown:<24} {about}"[:150].rstrip())
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """``python -m paracosm.admin.settings <file> set <name> <value> [--new]``,
    ``... get <name>``, ``... list`` or ``... undo``."""
    args = list(sys.argv[1:] if argv is None else argv)
    new = "--new" in args
    args = [a for a in args if a != "--new"]
    if len(args) < 2:
        print("usage: settings <file> set <name> <value> | get <name> | list | undo",
              file=sys.stderr)  # fmt: skip
        return 2
    path, action, rest = Path(args[0]), args[1], args[2:]
    try:
        if action == "list":
            print(listing(path))
            return 0
        if action == "get" and len(rest) == 1:
            value = read(path, rest[0])
            print("" if value is None else json.dumps(value, ensure_ascii=False))
            return 0
        if action == "undo":
            if put_back(path):
                print("The settings are as they were before the last change.")
                return 0
            print("There is no earlier copy to put back.", file=sys.stderr)
            return 1
        if action == "set" and len(rest) >= 2:
            print(apply(path, rest[0], " ".join(rest[1:]), new=new))
            return 0
    except Refused as refused:
        print(f"not changed: {refused}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"there is no settings file at {path}", file=sys.stderr)
        return 1
    except PermissionError:
        print(f"{path} is the administrator's file: run this with sudo, or use the short "
              "command `paracosm set`, which asks for you", file=sys.stderr)  # fmt: skip
        return 1
    print("usage: settings <file> set <name> <value> | get <name> | list | undo", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
