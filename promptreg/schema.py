"""Variable schema checks for prompt templates.

A template declares its variables in a JSON meta header, for example:

    {"customer_name": {"type": "str", "max_length": 80},
     "tone": {"type": "str", "enum": ["formal", "friendly"], "default": "formal"},
     "items": {"type": "list", "required": false}}
"""
from __future__ import annotations

import math
from typing import Any

TYPES = {
    "str": str,
    "int": int,
    "float": (int, float),
    "bool": bool,
    "list": list,
    "dict": dict,
}
SPEC_KEYS = {"type", "required", "default", "enum", "max_length", "description"}


def check_spec(variables: Any) -> list[str]:
    """Problems with the schema itself (bad types, unknown keys)."""
    if not isinstance(variables, dict):
        return ["'variables' must be an object"]
    errors = []
    for name, spec in variables.items():
        if not isinstance(spec, dict):
            errors.append(f"{name}: spec must be an object")
            continue
        extra = set(spec) - SPEC_KEYS
        if extra:
            errors.append(f"{name}: unknown spec keys {sorted(extra)}")
        if spec.get("type", "str") not in TYPES:
            errors.append(f"{name}: unknown type {spec.get('type')!r}")
        if "default" in spec and _type_error(spec, spec["default"]):
            errors.append(f"{name}: default does not match type {spec.get('type', 'str')}")
    return errors


def _type_error(spec: dict, value: Any) -> str | None:
    kind = spec.get("type", "str")
    expected = TYPES[kind]
    # bool is a subclass of int; a True must not pass as an int or float
    if isinstance(value, bool) and kind != "bool":
        return f"expected {kind}, got bool"
    if not isinstance(value, expected):
        return f"expected {kind}, got {type(value).__name__}"
    if kind == "float" and isinstance(value, float) and not math.isfinite(value):
        return "expected a finite number"
    return None


def validate(variables: dict, values: dict) -> tuple[dict, list[str]]:
    """Check values against the schema. Returns (values with defaults filled, errors)."""
    errors: list[str] = []
    resolved: dict = {}
    for name in sorted(set(values) - set(variables)):
        errors.append(f"unknown variable '{name}'")
    for name, spec in variables.items():
        if name not in values:
            if "default" in spec:
                resolved[name] = spec["default"]
            elif spec.get("required", True):
                errors.append(f"missing required variable '{name}'")
            continue
        value = values[name]
        problem = _type_error(spec, value)
        if problem:
            errors.append(f"'{name}': {problem}")
            continue
        if "enum" in spec and value not in spec["enum"]:
            errors.append(f"'{name}': {value!r} is not one of {spec['enum']}")
        if "max_length" in spec and hasattr(value, "__len__") and len(value) > spec["max_length"]:
            errors.append(f"'{name}': length {len(value)} is over max_length {spec['max_length']}")
        resolved[name] = value
    return resolved, errors
