"""Checks a payload against the structure its provider publishes."""

import json
from datetime import datetime
from functools import cache

from jsonschema import Draft202012Validator, FormatChecker

from jevfmt.config import SCHEMAS_DIR

# Marks a definition that build_schemas.py didn't extract.
LEFT_OUT = "left out"

FORMATS = FormatChecker(formats=())


@FORMATS.checks("date-time", raises=ValueError)
def _is_date_time(value: object) -> bool:
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


@FORMATS.checks("date", raises=ValueError)
def _is_date(value: object) -> bool:
    return not isinstance(value, str) or bool(datetime.strptime(value, "%Y-%m-%d"))


@cache
def load_schema(app: str, action: str) -> dict:
    return json.loads((SCHEMAS_DIR / app / f"{action}.json").read_text())


def problems(payload: object, schema: dict) -> list[str]:
    """What is wrong with payload: broken constraints, and keys that the
    provider doesn't document. An empty list means it is valid."""
    validator = Draft202012Validator(schema, format_checker=FORMATS)
    found = [f"{e.json_path}: {e.message[:200]}" for e in validator.iter_errors(payload)]
    _undocumented(payload, [schema], schema["$defs"], "$", found)
    return found


def _expand(schemas: list[dict], defs: dict) -> list[dict]:
    """The schemas with references and alternatives followed."""
    out, queue, seen = [], list(schemas), set()
    while queue:
        node = queue.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        out.append(node)
        if "$ref" in node:
            name = node["$ref"].removeprefix("#/$defs/").replace("~1", "/").replace("~0", "~")
            queue.append(defs[name])
        for key in ("allOf", "anyOf"):
            queue.extend(node.get(key, ()))
    return out


def _undocumented(value, schemas: list[dict], defs: dict, path: str, found: list[str]) -> None:
    if not isinstance(value, dict | list):
        return
    nodes = _expand(schemas, defs)
    if any(n.get("$comment") == LEFT_OUT for n in nodes):
        found.append(f"{path}: the extracted schema doesn't cover this value")
        return
    if isinstance(value, list):
        items = [n["items"] for n in nodes if "items" in n]
        for i, item in enumerate(value):
            _undocumented(item, items, defs, f"{path}[{i}]", found)
        return
    # An object type that names no properties accepts any.
    free_form = any(
        n.get("additionalProperties") is True
        or (n.get("type") == "object" and not {"properties", "additionalProperties"} & n.keys())
        for n in nodes
    )
    for key, item in value.items():
        options = [
            n["properties"][key] if key in n.get("properties", {}) else n["additionalProperties"]
            for n in nodes
            if key in n.get("properties", {}) or isinstance(n.get("additionalProperties"), dict)
        ]
        if options:
            _undocumented(item, options, defs, f"{path}.{key}", found)
        elif not free_form and not any(key in n.get("required", ()) for n in nodes):
            found.append(f"{path}.{key}: undocumented key")
