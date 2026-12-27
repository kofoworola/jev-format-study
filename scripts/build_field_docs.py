"""Collects a description of each field that the review page shows.

    uv run python scripts/build_field_docs.py

The descriptions come from the published API specs that schemas/ is extracted
from. Where a spec doesn't describe a field, Composio's description is used if
COMPOSIO_API_KEY is set. That only looks up schemas, and runs no action.

The result goes to .cache/field_docs.json, which isn't committed: the text is
the providers' own, and some of them state no license for it.
"""

import csv
import html
import json
import re
import sys
from pathlib import Path

import httpx
from graphql import build_client_schema, get_introspection_query, get_named_type

sys.path.insert(0, str(Path(__file__).parent))
from build_schemas import CACHE, download, lookup, read
from jevfmt.config import DATA_DIR, ROOT, load_actions, load_specs
from jevfmt.secrets import api_key

TARGET = ROOT / ".cache" / "field_docs.json"
LONGEST = 400
DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
COMPOSIO = "https://backend.composio.dev/api/v3/tools"
# The Composio toolkit of each app whose spec leaves many fields undescribed,
# and its tool for each action. Its results are inside "data".
TOOLKITS = {"github": "github", "hubspot": "hubspot", "calcom": "cal"}
TOOLS = {
    "GITHUB_GET_ISSUE": "GITHUB_GET_AN_ISSUE",
    "GITHUB_GET_PULL_REQUEST": "GITHUB_GET_A_PULL_REQUEST",
    "GITHUB_LIST_WORKFLOW_RUNS": "GITHUB_LIST_WORKFLOW_RUNS_FOR_A_REPOSITORY",
    "GITHUB_GET_LATEST_RELEASE": "GITHUB_GET_THE_LATEST_RELEASE",
    "HUBSPOT_GET_TICKET": "HUBSPOT_GET_TICKET",
    "HUBSPOT_SEARCH_CONTACTS": "HUBSPOT_SEARCH_CONTACTS_BY_CRITERIA",
    "HUBSPOT_SEARCH_DEALS": "HUBSPOT_GET_DEALS",
    "CALCOM_LIST_SLOTS": "CAL_GET_AVAILABLE_SLOTS_INFO",
    "CALCOM_LIST_BOOKINGS": "CAL_FETCH_ALL_BOOKINGS",
    "CALCOM_GET_BOOKING": "CAL_RETRIEVE_BOOKING_DETAILS_BY_UID",
}


def plain(text: str) -> str:
    """A description without HTML and Markdown, cut at a sentence if it is long."""
    text = re.sub(r"</?[a-zA-Z][^>]*>", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", html.unescape(text))
    text = re.sub(r"\s+", " ", re.sub(r"[`*]|^#+\s*", "", text, flags=re.M)).strip()
    text = re.sub(r"\s*(Learn more|Read more)[^.]*\.?$", "", text)
    if len(text) <= LONGEST:
        return text
    cut = text[:LONGEST]
    end = cut.rfind(". ")
    return cut[: end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"


def expand(nodes: list, resolve) -> list[dict]:
    """The nodes with references and alternatives followed, nearest first."""
    out, queue, seen = [], list(nodes), set()
    while queue:
        node = queue.pop(0)
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        out.append(node)
        if "$ref" in node:
            queue.append(resolve(node["$ref"].removeprefix("#/")))
        for key in ("allOf", "anyOf", "oneOf"):
            queue.extend(node.get(key, ()))
    return out


def kind_of(value) -> str:
    names = {dict: "object", list: "array", bool: "boolean", int: "integer", float: "number"}
    return names.get(type(value), "string" if isinstance(value, str) else "")


def note(out: dict, path: str, value, text: str, enum: list) -> None:
    entry = out.setdefault(path, {"type": "", "text": "", "enum": []})
    entry["type"] = entry["type"] or kind_of(value)
    entry["text"] = entry["text"] or plain(text)
    entry["enum"] = entry["enum"] or [str(e) for e in enum if e not in (None, "")]


def walk(value, nodes: list[dict], resolve, path: str, out: dict) -> None:
    """Adds an entry for every key in value. Items of a list share a path."""
    if isinstance(value, list):
        items = expand([n["items"] for n in nodes if "items" in n], resolve)
        for item in value:
            walk(item, items, resolve, path + "[]", out)
    elif isinstance(value, dict):
        for key, inner in value.items():
            found = [n["properties"][key] for n in nodes if key in (n.get("properties") or {})]
            found = found or [n.get("additionalProperties") for n in nodes]
            below = expand(found, resolve)
            text = next((n["description"] for n in below if n.get("description")), "")
            enum = next((n["enum"] for n in below if n.get("enum")), [])
            # Some keys are data, such as a day or a calendar's address. They share an entry.
            name = "<date>" if DATE.match(key) else "<id>" if "." in key else key
            here = f"{path}.{name}" if path else name
            note(out, here, inner, text, enum)
            walk(inner, below, resolve, here, out)


def walk_graphql(value, kinds: list, schema, path: str, out: dict) -> None:
    if isinstance(value, list):
        for item in value:
            walk_graphql(item, kinds, schema, path + "[]", out)
    elif isinstance(value, dict):
        options = [
            o
            for k in kinds
            for o in (schema.get_possible_types(k) if hasattr(k, "types") else [k])
            if hasattr(o, "fields")
        ]
        for key, inner in value.items():
            fields = [o.fields[key] for o in options if key in o.fields]
            named = [get_named_type(f.type) for f in fields]
            text = next((f.description for f in fields if f.description), "")
            enum = next((list(n.values) for n in named if hasattr(n, "values")), [])
            here = f"{path}.{key}" if path else key
            note(out, here, inner, text, enum)
            walk_graphql(inner, named, schema, here, out)


def shopify() -> dict:
    # The copy that schemas/ is built from was fetched without descriptions.
    file = CACHE / "shopify_described"
    if not file.exists():
        query = {"query": get_introspection_query(descriptions=True)}
        response = httpx.post(load_specs()["shopify"].url, json=query, timeout=90)
        file.write_bytes(response.raise_for_status().content)
    return build_client_schema(json.loads(file.read_bytes())["data"], assume_valid=True)


def response_node(spec: dict, kind: str, operation: str) -> dict:
    if kind == "google_discovery":
        methods = [m for r in spec["resources"].values() for m in r.get("methods", {}).values()]
        return next(m["response"] for m in methods if m["id"] == operation)
    method, path = operation.split(" ", 1)
    response = spec["paths"][path][method]["responses"]["200"]
    if "$ref" in response:
        response = lookup(spec, response["$ref"].removeprefix("#/"))
    return response["content"]["application/json"]["schema"]


def composio(toolkit: str) -> list[dict]:
    file = CACHE / f"composio_{toolkit}"
    if not file.exists():
        params = {"toolkit_slug": toolkit, "limit": 1000, "toolkit_versions": "latest"}
        headers = {"x-api-key": api_key("COMPOSIO_API_KEY").get_secret_value()}
        response = httpx.get(COMPOSIO, params=params, headers=headers, timeout=90)
        file.write_text(json.dumps(response.raise_for_status().json()["items"]))
    return json.loads(file.read_text())


def described(node, defs: dict, path: str = "", depth: int = 0, out: dict | None = None) -> dict:
    """The description of each path in a JSON Schema."""
    out = {} if out is None else out
    if depth > 12:
        return out
    below = expand([node], lambda name: defs.get(name.split("/")[-1], {}))
    for n in below:
        for key, inner in (n.get("properties") or {}).items():
            here = f"{path}.{key}" if path else key
            text = inner.get("description", "") if isinstance(inner, dict) else ""
            out[here] = out.get(here) or plain(text)
            described(inner, defs, here, depth + 1, out)
        if isinstance(n.get("items"), dict):
            described(n["items"], defs, path + "[]", depth + 1, out)
    return out


def fill_gaps(action: str, app: str, fields: dict) -> None:
    """Describes the fields that the spec doesn't."""
    tools = composio(TOOLKITS[app])
    tool = next(t for t in tools if t["slug"] == TOOLS[action])
    schema = tool["output_parameters"]
    texts = described(schema, schema.get("$defs", {}))
    # HubSpot's records keep their fields in "properties", and not every tool lists them.
    kind = next((k for k in ("TICKET", "CONTACT", "DEAL") if app == "hubspot" and k in action), "")
    shared: dict[str, str] = {}
    for t in tools if kind else ():
        if kind in t["slug"]:
            s = t.get("output_parameters") or {}
            for path, text in described(s, s.get("$defs", {})).items():
                if ".properties." in path and text:
                    shared.setdefault(path.rsplit(".", 1)[1], text)
    for path, entry in fields.items():
        # HubSpot's tools are for other operations, so only the record fields match.
        if entry["text"] or (kind and "properties." not in path):
            continue
        text = texts.get(f"data.{path}", "")
        if not text and "properties." in path:
            text = shared.get(path.rsplit(".", 1)[1], "")
        if text:
            entry["text"], entry["from"] = text, "Composio"


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    results: dict[str, list] = {}
    with (DATA_DIR / "annotation" / "annotator_a.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            results.setdefault(row["action"], []).append(json.loads(row["result"]))
    specs, loaded, docs = load_specs(), {}, {}
    for action in load_actions().actions:
        payloads = results.get(action.action)
        if not payloads:
            continue
        spec, out = specs[action.spec], {}
        if spec.format == "graphql":
            schema = loaded.setdefault(action.spec, None) or shopify()
            loaded[action.spec] = schema
            for payload in payloads:
                walk({k: v for k, v in payload.items() if k != "data"}, [], None, "", out)
                note(out, "data", payload.get("data"), "", [])
                walk_graphql(payload.get("data"), [schema.query_type], schema, "data", out)
        else:
            if action.spec not in loaded:
                file = CACHE / action.spec
                if not file.exists():
                    file.write_bytes(download(spec))
                loaded[action.spec] = read(file.read_bytes(), spec.url.endswith(".yaml"))[0]
            document = loaded[action.spec]
            google = spec.format == "google_discovery"

            def resolve(name, document=document, google=google):
                return document["schemas"][name] if google else lookup(document, name)

            root = response_node(document, spec.format, action.operation)
            if action.wrapped_in:
                root = {"properties": {action.wrapped_in: root}}
            for payload in payloads:
                walk(payload, expand([root], resolve), resolve, "", out)
        if action.action in TOOLS:
            try:
                fill_gaps(action.action, action.app, out)
            except (RuntimeError, httpx.HTTPError) as error:
                print(f"No descriptions from Composio: {type(error).__name__}")
        docs[action.action] = {"source": spec.url, "version": spec.version, "fields": out}
        count = sum(bool(e["text"]) for e in out.values())
        print(f"{count:4} of {len(out):3} fields described  {action.action}")
    TARGET.write_text(json.dumps(docs, ensure_ascii=False))
    print(TARGET)


if __name__ == "__main__":
    main()
