"""Where the engine's own read-only files live (prompts, strings, worlds, config)."""

from __future__ import annotations

import os
from pathlib import Path

ENGINE_ROOT = Path(os.environ.get("PARACOSM_ROOT") or Path(__file__).resolve().parents[2])
STRINGS_DIR = ENGINE_ROOT / "strings"
PROMPTS_DIR = ENGINE_ROOT / "prompts"
WORLDS_DIR = ENGINE_ROOT / "worlds"
CONFIG_DIR = ENGINE_ROOT / "config"
WIDGETS_DIR = ENGINE_ROOT / "widgets"  # the small drawings a Telegram message can hold
# The terms and notices live with the repository's other documents, beside the engine.
LEGAL_DIR = ENGINE_ROOT.parent / "docs" / "legal"
SITE_DIR = ENGINE_ROOT.parent / "site"  # the app's web build, made ahead of time
# Which version of the code this is: written beside the game by start.sh when it fetches it.
VERSION_FILE = ENGINE_ROOT.parent / "VERSION"


def code_version(file: Path | None = None) -> str:
    """The commit this copy of the game was fetched at, or nothing if that was not written
    down (a working copy, or a copy put in place by an older installer)."""
    try:
        words = (file or VERSION_FILE).read_text(encoding="utf-8")[:64].strip()
    except OSError:
        return ""
    return words if len(words) == 40 and all(c in "0123456789abcdef" for c in words) else ""
