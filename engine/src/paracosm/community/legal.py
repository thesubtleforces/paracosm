"""The terms, the privacy notice, the content policy and the refund policy, as a player is
given them.

The words live in ``docs/legal``. Who the seller is, how to reach them and which law
applies are settings (``[legal]``), filled into the words here, so that approving the
texts never means editing them. The same filled text goes to the chat as a file and to
the app's pages.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from paracosm.config import Config
from paracosm.paths import LEGAL_DIR

DOCS: dict[str, str] = {
    "terms": "terms.md",
    "privacy": "privacy.md",
    "content": "content-policy.md",
    "refunds": "refunds.md",
}
BLANK = re.compile(r"\{\{([a-z_]+)\}\}")
# What stands where a setting has not been given yet.
UNSET: dict[str, str] = {
    "seller": "the maker of Paracosm",
    "address": "address on request",
    "contact": "/support in the game",
    "privacy_contact": "/support in the game",
    "law": "the place where the seller is established",
    "updated": "not yet dated",
}
DRAFT_LINE = "> This is a draft. It is not yet in force."


def is_draft(config: Config) -> bool:
    return config.terms_version.startswith("draft")


def facts(config: Config) -> dict[str, str]:
    """What fills the blanks: the settings, or the plain words that stand in for them."""
    section = config.section("legal")

    def given(name: str) -> str:
        return " ".join(str(section.get(name) or "").split())

    found = {name: given(name) or standing for name, standing in UNSET.items()}
    if not given("privacy_contact") and given("contact"):
        found["privacy_contact"] = given("contact")
    found["version"] = config.terms_version
    return found


def markdown(name: str, config: Config, folder: Path | None = None) -> str | None:
    """One document with its blanks filled, or None if there is no such document here."""
    file = DOCS.get(name)
    path = (folder or LEGAL_DIR) / file if file else None
    if path is None or not path.is_file():
        return None
    return fill(path.read_text(encoding="utf-8"), facts(config), draft=is_draft(config))


def fill(text: str, values: Mapping[str, str], *, draft: bool) -> str:
    lines = text.splitlines()
    # The note to the owner at the top of each file is not for players. While the terms
    # are a draft, one line says so in its place.
    start = next((i for i, line in enumerate(lines) if line.startswith(">")), None)
    if start is not None:
        end = start
        while end < len(lines) and lines[end].startswith(">"):
            end += 1
        lines[start:end] = [DRAFT_LINE] if draft else []
        if not draft and start < len(lines) and not lines[start].strip():
            del lines[start]  # the blank line the note left behind
    filled = BLANK.sub(lambda m: values.get(m.group(1), m.group(0)), "\n".join(lines))
    return filled.strip() + "\n"


def title(text: str) -> str:
    first = next((line for line in text.splitlines() if line.startswith("# ")), "")
    return first[2:].strip()


def _inline(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return re.sub(r"\[(.+?)\]\((.+?)\)", r"\1 (\2)", text)


def plain(text: str) -> str:
    """The same words for a text file on a phone: no markup, tables as lists, and each
    paragraph on one line so that the reader's own screen wraps it."""
    out: list[str] = []
    paragraph: list[str] = []
    columns: list[str] = []

    def flush() -> None:
        if paragraph:
            out.append(_inline(" ".join(paragraph)))
            paragraph.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            flush()
            if out and out[-1] != "":
                out.append("")
            columns = columns if stripped.startswith("|") else []
            continue
        if stripped.startswith("|"):
            flush()
            cells = [_inline(cell.strip()) for cell in stripped.strip("|").split("|")]
            if all(set(cell) <= set("-: ") for cell in cells):
                continue  # the rule under a table's heading
            if not columns:
                columns = cells
                continue
            out.append(f"• {cells[0]}")
            for heading, cell in zip(columns[1:], cells[1:], strict=False):
                if cell:
                    out.append(f"    {heading}: {cell}")
            continue
        columns = []
        if stripped.startswith("#"):
            flush()
            words = stripped.lstrip("#").strip()
            if out and out[-1] != "":
                out.append("")
            out.append(_inline(words).upper())
            out.append("")
        elif stripped.startswith(">"):
            flush()
            out.append(_inline(stripped.lstrip("> ").strip()))
        elif re.match(r"^([-*]|\d+\.)\s", stripped):
            flush()
            mark, _, words = stripped.partition(" ")
            paragraph.append(("• " if mark in "-*" else f"{mark} ") + words.strip())
        else:
            paragraph.append(stripped)
    flush()
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + "\n"


def file_name(name: str) -> str:
    return f"paracosm-{name}.txt"
