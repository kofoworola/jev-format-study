import sys

import pytest

from jevfmt.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("graphql")
from build_schemas import bundle, read  # noqa: E402


def test_yaml_is_read_as_json_would_be():
    text = b"country: NO\ndate: 2026-12-19\noperator: =\nok: true\nNO: x\n"
    document, _ = read(text, is_yaml=True)
    assert document == {
        "country": "NO",
        "date": "2026-12-19",
        "operator": "=",
        "ok": True,
        "NO": "x",
    }


def test_key_order_does_not_change_the_hash():
    assert read(b'{"a": 1, "b": 2}', False)[1] == read(b'{"b": 2, "a": 1}', False)[1]
    assert read(b'{"a": 1}', False)[1] != read(b'{"a": 2}', False)[1]


def test_nullable_and_overlapping_options():
    schema = bundle({"oneOf": [{"type": "string", "nullable": True}]}, resolve=None)
    assert schema["anyOf"] == [{"anyOf": [{"type": "string"}, {"type": "null"}]}]


def test_references_beyond_the_limit_are_marked():
    def resolve(name):
        return {"type": "object", "properties": {"next": {"$ref": f"#/n{int(name[1:]) + 1}"}}}

    defs = bundle({"$ref": "#/n0"}, resolve)["$defs"]
    assert defs["n0"]["type"] == "object"
    assert list(defs.values())[-1] == {"$comment": "left out"}
