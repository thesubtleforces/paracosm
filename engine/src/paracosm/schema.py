"""A small JSON-schema checker for model answers.

It covers the subset the engine's own schemas use: objects with required and closed
properties, arrays with item and length rules, strings with enums and length limits,
booleans and bounded numbers. A model's answer is never trusted until it passes here,
whether or not the vendor promised to follow the schema.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class SchemaError(ValueError):
    def __init__(self, path: str, message: str) -> None:
        self.path = "$" + path
        self.message = message
        super().__init__(f"{self.path}: {message}")


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    raise SchemaError("", f"unsupported schema type: {expected}")


def validate(value: Any, schema: Mapping[str, Any], path: str = "") -> None:
    """Raise ``SchemaError`` at the first place ``value`` does not fit ``schema``."""
    expected = schema.get("type")
    if expected is not None:
        kinds = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(value, kind) for kind in kinds):
            raise SchemaError(path, f"expected {' or '.join(kinds)}")
    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(path, f"must be one of {list(schema['enum'])}")

    if isinstance(value, dict):
        properties: Mapping[str, Any] = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                raise SchemaError(f"{path}.{name}", "is required")
        if schema.get("additionalProperties") is False:
            for name in value:
                if name not in properties:
                    raise SchemaError(f"{path}.{name}", "is not allowed")
        for name, sub in properties.items():
            if name in value:
                validate(value[name], sub, f"{path}.{name}")
    elif isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise SchemaError(path, f"needs at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise SchemaError(path, f"allows at most {schema['maxItems']} items")
        items = schema.get("items")
        if isinstance(items, Mapping):
            for index, item in enumerate(value):
                validate(item, items, f"{path}[{index}]")
    elif isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise SchemaError(path, "is too short")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise SchemaError(path, "is too long")
    elif isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise SchemaError(path, f"must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise SchemaError(path, f"must be at most {schema['maximum']}")


def is_valid(value: Any, schema: Mapping[str, Any]) -> bool:
    try:
        validate(value, schema)
    except SchemaError:
        return False
    return True


# Keywords a vendor's strict mode may reject. They are still enforced here, by code.
_LOCAL_ONLY = ("minItems", "maxItems", "minLength", "maxLength", "minimum", "maximum")


def for_vendor(schema: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of a schema with only the keywords every vendor's strict mode accepts."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _LOCAL_ONLY:
            continue
        if key == "properties" and isinstance(value, Mapping):
            out[key] = {name: for_vendor(sub) for name, sub in value.items()}
        elif key == "items" and isinstance(value, Mapping):
            out[key] = for_vendor(value)
        else:
            out[key] = value
    return out
