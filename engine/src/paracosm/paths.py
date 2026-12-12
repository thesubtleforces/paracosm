"""Where the engine's own read-only files live (prompts, strings, worlds, config)."""

from __future__ import annotations

import os
from pathlib import Path

ENGINE_ROOT = Path(os.environ.get("PARACOSM_ROOT") or Path(__file__).resolve().parents[2])
STRINGS_DIR = ENGINE_ROOT / "strings"
PROMPTS_DIR = ENGINE_ROOT / "prompts"
WORLDS_DIR = ENGINE_ROOT / "worlds"
CONFIG_DIR = ENGINE_ROOT / "config"
# The terms and notices live with the repository's other documents, beside the engine.
LEGAL_DIR = ENGINE_ROOT.parent / "docs" / "legal"
SITE_DIR = ENGINE_ROOT.parent / "site"  # the app's web build, made ahead of time
