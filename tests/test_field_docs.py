import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "build_field_docs.py"
spec = importlib.util.spec_from_file_location("build_field_docs", SCRIPT)
docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs)

DEFS = {
    "Money": {"description": "An amount.", "properties": {"unit": {"enum": ["p", None]}}},
}


def test_fields_are_found_through_lists_references_and_alternatives():
    root = {
        "properties": {
            "data": {"items": {"properties": {"price": {"anyOf": [{"$ref": "#/Money"}]}}}},
        }
    }
    out = {}
    payload = {"data": [{"price": {"unit": "p"}, "extra": 1}], "2027-01-02": [], "a@b.example": 1}
    docs.walk(payload, [root], DEFS.get, "", out)
    assert out["data[].price"] == {"type": "object", "text": "An amount.", "enum": []}
    assert out["data[].price.unit"]["enum"] == ["p"]
    assert out["data[].extra"] == {"type": "integer", "text": "", "enum": []}
    assert {"<date>", "<id>"} <= out.keys()


def test_descriptions_lose_their_markup_and_are_cut_at_a_sentence():
    assert docs.plain("<p>The `id`. See [docs](https://x.y).</p>") == "The id. See docs."
    long = "A first sentence. " + "A second one that is long enough to reach the shortest cut. " * 2
    cut = docs.plain(long + "word " * 100)
    assert cut == long.strip()
