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


def test_the_page_saves_answers_and_never_sends_labels(tmp_path):
    path = tmp_path / "annotator_a.csv"
    path.write_bytes(annotation.FILES["a"].read_bytes())
    before = annotation.read(path)
    http = annotation.server(path, 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"

    def post(body, kind="application/json"):
        data = json.dumps(body).encode()
        request = urllib.request.Request(f"{url}/save", data, {"Content-Type": kind})
        return urllib.request.urlopen(request).status

    try:
        cases = json.load(urllib.request.urlopen(f"{url}/cases"))
        assert "label" not in cases[0] and "hallucination" not in cases[0]
        good = {"number": before[5]["number"], "answer": "made up", "comment": "é, “x”"}
        assert post(good) == 200
        for body, kind in ((good | {"answer": "no"}, "application/json"), (good, "text/plain")):
            with pytest.raises(urllib.error.HTTPError):
                post(body, kind)
    finally:
        http.shutdown()
        http.server_close()
    before[5] |= {"answer": "made up", "comment": "é, “x”"}
    assert annotation.read(path) == before
