"""The text catalogue: every line a player reads comes from one file.

Strings are plain text. Each platform's renderer escapes and styles them, so the same
catalogue serves Telegram and the app, and a translation is one more file.
"""

from __future__ import annotations

import string
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from paracosm.paths import STRINGS_DIR


class MissingString(KeyError):
    pass


class _Strict(dict[str, Any]):
    def __missing__(self, key: str) -> Any:
        raise MissingString(f"missing value for {{{key}}}")


def _flatten(prefix: str, node: Mapping[str, Any], out: dict[str, str | list[str]]) -> None:
    for key, value in node.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            _flatten(name, value, out)
        elif isinstance(value, str):
            out[name] = value
        elif isinstance(value, list) and all(isinstance(v, str) for v in value):
            out[name] = list(value)
        else:
            raise ValueError(f"catalogue entry {name} must be text or a list of text")


class Catalogue:
    def __init__(self, path: Path | None = None, *, locale: str = "en") -> None:
        self.path = path or (STRINGS_DIR / f"{locale}.toml")
        with open(self.path, "rb") as fh:
            raw = tomllib.load(fh)
        self._strings: dict[str, str | list[str]] = {}
        _flatten("", raw, self._strings)

    def has(self, key: str) -> bool:
        return key in self._strings

    def keys(self) -> list[str]:
        return sorted(self._strings)

    def fields(self, key: str) -> set[str]:
        """The placeholder names a string expects."""
        value = self._strings[key]
        texts = value if isinstance(value, list) else [value]
        names: set[str] = set()
        for text in texts:
            for _, field_name, _, _ in string.Formatter().parse(text):
                if field_name:
                    names.add(field_name.split(".")[0].split("[")[0])
        return names

    def t(self, key: str, /, **values: Any) -> str:
        """Look up a string and fill in its placeholders."""
        return self.variant(key, 0, **values)

    def variant(self, key: str, index: int, /, **values: Any) -> str:
        """Like ``t``, choosing one of several phrasings when the entry is a list."""
        try:
            value = self._strings[key]
        except KeyError as exc:
            raise MissingString(key) from exc
        text = value[index % len(value)] if isinstance(value, list) else value
        return text.format_map(_Strict(values))

    def count(self, key: str) -> int:
        value = self._strings.get(key)
        return len(value) if isinstance(value, list) else (1 if value is not None else 0)
