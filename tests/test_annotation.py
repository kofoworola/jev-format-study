import importlib.util
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "annotation.py"
spec = importlib.util.spec_from_file_location("annotation", SCRIPT)
annotation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(annotation)

TRUTH = {"1": "supported", "2": "hallucinated", "3": "supported", "4": "hallucinated"}


def rows(*answers: str) -> list[dict]:
    return [{"number": n, "answer": a, "comment": ""} for n, a in zip(TRUTH, answers, strict=True)]


def test_one_person_gets_label_noise_and_no_kappa():
    out = annotation.compare(
        {"a": rows("supported", "supported", "supported", "made up"), "b": rows("", "", "", "")},
        TRUTH,
    )
    assert "needs a second annotator" in out[1]
    assert out[2].startswith("differs from the label: 1 (25.0%")
    assert out[3] == "  2: labelled hallucinated, answered supported"


def test_two_people_get_kappa_and_count_only_shared_disagreement():
    out = annotation.compare(
        {
            "a": rows("supported", "supported", "supported", "made up"),
            "b": rows("supported", "made up", "supported", "made up"),
        },
        TRUTH,
    )
    assert out[1] == "Cohen's kappa: 0.500"
    assert out[2].startswith("differs from the label: 0")


@pytest.mark.parametrize("answers", [("supported", "", "", ""), ("", "", "", ""), ("yes",) * 4])
def test_unfinished_or_unknown_answers_stop_the_scoring(answers):
    with pytest.raises(SystemExit):
        annotation.compare({"a": rows(*answers)}, TRUTH)


def test_three_people_get_fleiss_kappa_and_the_majority_decides():
    right = rows("supported", "made up", "supported", "made up")
    wrong = rows("supported", "supported", "supported", "made up")
    out = annotation.compare(
        {"a": wrong, "b": right, "c": wrong, "d": rows("made up", "", "", "")},
        TRUTH,
        {"a": "Ann", "b": "Ben", "c": "Cy", "d": "Di"},
    )
    assert out[1] == "Fleiss' kappa: 0.625"
    assert out[3] == "  2: labelled hallucinated, answered supported by 2 of 3"
    assert "Ben: differs on 0 (0.0%)" in out
    assert out[-1] == "left out, not finished: Di (1 of 4)"


def test_each_person_can_open_and_change_only_their_own_answers(tmp_path):
    cases = [
        {"number": str(n), "answer": "supported", "comment": "mine", "draft_reply": "Hi"}
        for n in range(20)
    ]
    annotation.write_rows(tmp_path / "annotator_a.csv", cases)
    (tmp_path / "annotators.json").write_text('{"a": {"name": "Ann"}}')
    links = tmp_path / "links.json"
    people = annotation.People(tmp_path, links)
    http = annotation.server(people, 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()

    def call(path, key, body=None, kind="application/json"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{http.server_port}{path}",
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": kind, "X-Review-Key": key},
        )
        try:
            with urllib.request.urlopen(request) as r:
                assert "noindex" in r.headers["X-Robots-Tag"]
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    invite = people.keys["invite"]
    try:
        assert call("/", "")[0] == 200
        for path in ("/me", "/cases", "/fields"):
            assert call(path, "")[0] == call(path, "wrong")[0] == 403
        assert call("/cases", invite)[0] == 403
        assert call("/join", people.keys["a"], {"name": "Eve"})[0] == 403
        assert call("/join", "", {"name": "Eve"})[0] == 403

        status, body = call("/join", invite, {"name": "  Zoë   Li "})
        key = json.loads(body)["key"]
        assert status == 200
        assert json.loads(call("/me", key)[1])["name"] == "Zoë Li"
        assert call("/join", invite, {"name": "zoë li"})[0] == 409
        assert call("/join", invite, {"name": "ann"})[0] == 409
        assert call("/join", invite, {"name": " "})[0] == 409

        given = json.loads(call("/cases", key)[1])
        assert {r["number"] for r in given} == {r["number"] for r in cases}
        assert not any(r["answer"] or r["comment"] for r in given)

        good = {"number": "5", "answer": "made up", "comment": "é, “x”"}
        assert call("/save", key, good)[0] == 200
        assert call("/save", invite, good)[0] == 403
        assert call("/save", key, good | {"answer": "no"})[0] == 400
        assert call("/save", key, good | {"comment": 5})[0] == 400
        assert call("/save", key, good | {"comment": "x" * 30_000})[0] == 400
        assert call("/save", key, good, "text/plain")[0] == 400
    finally:
        http.shutdown()
        http.server_close()
    assert annotation.read(tmp_path / "annotator_a.csv") == cases
    saved = [r for r in annotation.read(tmp_path / "annotator_b.csv") if r["answer"]]
    assert [(r["number"], r["answer"], r["comment"]) for r in saved] == [("5", "made up", "é, “x”")]
    # After a restart, the same links work.
    assert annotation.People(tmp_path, links).find(key) == "b"


def test_the_annotation_files_never_hold_labels():
    for path in annotation.FOLDER.glob("annotator_?.csv"):
        assert not {"label", "hallucination", "id"} & set(annotation.read(path)[0])
