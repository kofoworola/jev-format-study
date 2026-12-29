"""Extracts one JSON Schema per action from the published API specs.

    uv run python scripts/build_schemas.py [--app APP] [--from-dir DIR] [--accept-changes]

Specs are downloaded to .cache/specs/ and checked against the SHA-256 in
config/specs.yaml. The results go to schemas/, which is committed, so the
fixtures can be tested offline. HubSpot's are the exception: its specs aren't
licensed for external use, so --app hubspot builds them on your computer. Only
the keywords that constrain a response are kept; descriptions and examples are
dropped.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import httpx
import yaml
from graphql import (
    GraphQLEnumType,
    GraphQLList,
    GraphQLNonNull,
    GraphQLScalarType,
    GraphQLSchema,
    build_client_schema,
    get_introspection_query,
    get_operation_ast,
    parse,
    validate,
)

from jevfmt.config import QUERIES_DIR, ROOT, SCHEMAS_DIR, load_actions, load_specs
from jevfmt.schema import LEFT_OUT

CACHE = ROOT / ".cache" / "specs"
# References further than this from the response are left out. The checks
# reject a fixture that uses one, so nothing goes unchecked.
MAX_REF_DEPTH = 5

KEPT = {"type", "enum", "const", "required", "format"}
SUBSCHEMAS = {"items", "additionalProperties", "not"}
LISTS = {"allOf", "anyOf", "oneOf"}


class TextLoader(yaml.CSafeLoader):
    """Reads YAML the way JSON would: dates and a bare "=" stay text, and only
    true and false are booleans. Otherwise Norway's country code, NO, is false."""


TextLoader.yaml_implicit_resolvers = {
    first: [
        (tag, pattern)
        for tag, pattern in resolvers
        if tag.rpartition(":")[2] not in ("timestamp", "value", "bool")
    ]
    for first, resolvers in yaml.CSafeLoader.yaml_implicit_resolvers.items()
}
TextLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile("^(?:true|false)$"), ["t", "f"]
)


def convert(node, refs: set[str]):
    """An OpenAPI or Google schema as JSON Schema. Adds the names it refers to
    to refs."""
    if isinstance(node, bool):
        return node
    if "$ref" in node:
        name = node["$ref"].removeprefix("#/")
        refs.add(name)
        return {"$ref": "#/$defs/" + escape(name)}
    out = {}
    for key, value in node.items():
        if key in KEPT and not (key == "required" and not isinstance(value, list)):
            out[key] = value
        elif key in SUBSCHEMAS and isinstance(value, dict | bool):
            out[key] = convert(value, refs)
        elif key in LISTS:
            # Published specs often list oneOf options that overlap, so that a
            # correct response matches several. Matching one is enough.
            name = "anyOf" if key == "oneOf" else key
            out[name] = [convert(v, refs) for v in value]
        elif key == "properties":
            out[key] = {name: convert(v, refs) for name, v in value.items()}
    if out.get("type") == "any":
        del out["type"]
    if node.get("nullable"):
        out = {"anyOf": [out, {"type": "null"}]}
    return out


def escape(name: str) -> str:
    return name.replace("~", "~0").replace("/", "~1")


def lookup(spec: dict, name: str):
    node = spec
    for part in name.split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def bundle(root: dict, resolve) -> dict:
    """root and everything it refers to, down to MAX_REF_DEPTH."""
    refs: set[str] = set()
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **convert(root, refs),
        "$defs": {},
    }
    level = refs
    for depth in range(MAX_REF_DEPTH + 1):
        following: set[str] = set()
        for name in sorted(level - schema["$defs"].keys()):
            schema["$defs"][name] = (
                convert(resolve(name), following)
                if depth < MAX_REF_DEPTH
                else {"$comment": LEFT_OUT}
            )
        level = following
    return schema


def openapi_schema(spec: dict, operation: str) -> dict:
    method, path = operation.split(" ", 1)
    response = spec["paths"][path][method]["responses"]["200"]
    if "$ref" in response:
        response = lookup(spec, response["$ref"].removeprefix("#/"))
    return bundle(response["content"]["application/json"]["schema"], lambda n: lookup(spec, n))


def google_schema(spec: dict, method_id: str) -> dict:
    for resource in spec["resources"].values():
        for method in resource.get("methods", {}).values():
            if method["id"] == method_id:
                return bundle(method["response"], lambda n: spec["schemas"][n])
    raise KeyError(method_id)


SCALARS = {"Int": "integer", "Float": "number", "Boolean": "boolean"}


def graphql_type(schema: GraphQLSchema, kind, selections) -> dict:
    if isinstance(kind, GraphQLNonNull):
        return graphql_type(schema, kind.of_type, selections)
    if isinstance(kind, GraphQLList):
        return {"type": "array", "items": graphql_field(schema, kind.of_type, selections)}
    if isinstance(kind, GraphQLEnumType):
        return {"type": "string", "enum": sorted(kind.values)}
    if isinstance(kind, GraphQLScalarType):
        out = {"type": SCALARS.get(kind.name, "string")}
        return out | ({"format": "date-time"} if kind.name == "DateTime" else {})
    properties, options = {}, []
    for node in selections:
        if node.kind == "inline_fragment":
            target = schema.get_type(node.type_condition.name.value)
            options.append(graphql_type(schema, target, node.selection_set.selections))
        else:
            field = kind.fields[node.name.value]
            inner = node.selection_set.selections if node.selection_set else ()
            properties[node.name.value] = graphql_field(schema, field.type, inner)
    if options:
        return {"anyOf": options}
    return {"type": "object", "properties": properties, "required": list(properties)}


def graphql_field(schema: GraphQLSchema, kind, selections) -> dict:
    out = graphql_type(schema, kind, selections)
    return out if isinstance(kind, GraphQLNonNull) else {"anyOf": [out, {"type": "null"}]}


def graphql_schema(spec: dict, query_file: str) -> dict:
    schema = build_client_schema(spec["data"], assume_valid=True)
    document = parse((QUERIES_DIR / query_file).read_text())
    if errors := validate(schema, document):
        raise ValueError(f"{query_file}: {errors}")
    operation = get_operation_ast(document)
    data = graphql_type(schema, schema.query_type, operation.selection_set.selections)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"data": data, "extensions": {"type": "object"}},
        "required": ["data"],
        "$defs": {},
    }


BUILDERS = {
    "openapi": openapi_schema,
    "google_discovery": google_schema,
    "graphql": graphql_schema,
}


def download(spec) -> bytes:
    if spec.format == "graphql":
        query = {"query": get_introspection_query(descriptions=False)}
        response = httpx.post(spec.url, json=query, timeout=90, follow_redirects=True)
    else:
        response = httpx.get(spec.url, timeout=90, follow_redirects=True)
    return response.raise_for_status().content


def read(content: bytes, is_yaml: bool) -> tuple[dict, str]:
    """A spec and the SHA-256 of its parsed content. The raw bytes won't do:
    Google returns the same spec with its keys in a different order each time."""
    # TextLoader is a safe loader.
    document = yaml.load(content, TextLoader) if is_yaml else json.loads(content)  # noqa: S506
    document = json.loads(json.dumps(document))  # YAML allows keys that aren't text.
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return document, hashlib.sha256(canonical.encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from-dir", type=Path, default=CACHE, help="where the specs are kept")
    parser.add_argument(
        "--accept-changes", action="store_true", help="use a spec whose SHA-256 has changed"
    )
    apps = sorted({a.app for a in load_actions().actions})
    parser.add_argument("--app", choices=apps, help="build the schemas of one app only")
    args = parser.parse_args()
    actions = [a for a in load_actions().actions if args.app in (None, a.app)]
    args.from_dir.mkdir(parents=True, exist_ok=True)

    loaded = {}
    for name, spec in load_specs().items():
        if args.app and name not in {a.spec for a in actions}:
            continue
        # Without --app, this also fetches the sources that only build_fixtures.py reads.
        file = args.from_dir / name
        if not file.exists():
            file.write_bytes(download(spec))
        loaded[name], digest = read(file.read_bytes(), is_yaml=spec.url.endswith(".yaml"))
        if digest != spec.sha256 and not args.accept_changes:
            sys.exit(f"{name} has changed: its SHA-256 is now {digest}")

    for action in actions:
        build = BUILDERS[load_specs()[action.spec].format]
        schema = build(loaded[action.spec], action.operation)
        if action.wrapped_in:
            defs, dialect = schema.pop("$defs"), schema.pop("$schema")
            schema = {
                "$schema": dialect,
                "type": "object",
                "properties": {"status": {"type": "string"}, action.wrapped_in: schema},
                "required": ["status", action.wrapped_in],
                "$defs": defs,
            }
        target = SCHEMAS_DIR / action.app / f"{action.action}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(schema, separators=(",", ":"), sort_keys=True) + "\n")
        print(f"{target.stat().st_size // 1024:6} KB  {action.action}")


if __name__ == "__main__":
    main()
