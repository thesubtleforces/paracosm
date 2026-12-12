"""Where the engine's own read-only files live (prompts, strings, worlds, config)."""

from __future__ import annotations

import os
from pathlib import Path

ENGINE_ROOT = Path(os.environ.get("PARACOSM_ROOT") or Path(__file__).resolve().parents[2])
STRINGS_DIR = ENGINE_ROOT / "strings"
PROMPTS_DIR = ENGINE_ROOT / "prompts"
WORLDS_DIR = ENGINE_ROOT / "worlds"
CONFIG_DIR = ENGINE_ROOT / "config"
