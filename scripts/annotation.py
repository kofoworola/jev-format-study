# ruff: noqa: E501
"""One or two people check a sample of the labels.

export   writes data/annotation/annotator_a.csv and annotator_b.csv: the same
         cases in a different order, without labels.
review   opens a local page for answering the cases, and saves each answer to
         the file. The second person adds --who b.
score    prints how often the answers differ from the labels. If both files are
         filled in, it also prints Cohen's kappa.
"""

import argparse
import csv
import json
import os
import webbrowser
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from statsmodels.stats.proportion import proportion_confint

from jevfmt.analysis import kappa
from jevfmt.config import DATA_DIR, ROOT, load_study
from jevfmt.dataset import moment
from jevfmt.seeds import rng

FOLDER = DATA_DIR / "annotation"
FIELD_DOCS = ROOT / ".cache" / "field_docs.json"
FILES = {who: FOLDER / f"annotator_{who}.csv" for who in "ab"}
ANSWERS = {"supported": "supported", "made up": "hallucinated"}


def all_cases() -> list[dict]:
    # Only the labels are used here, never a score, so the test guard isn't needed.
    return [
        json.loads(line)
        for split in ("development", "test")
        for line in (DATA_DIR / f"{split}.jsonl").open()
    ]


def export() -> None:
    if any(f.exists() for f in FILES.values()):
        raise SystemExit("The annotation files exist already. Delete them to export again.")
    study = load_study()
    strata = defaultdict(list)
    for c in all_cases():
        strata[(c["split"], (c["hallucination"] or {}).get("type", ""))].append(c)
    chosen = []
    for key, cases in sorted(strata.items()):
        count = round(len(cases) * study.dataset.annotation_share)
        chosen += rng(study.master_seed, "annotation", *key).sample(cases, count)
    FOLDER.mkdir(exist_ok=True)
    for who, path in FILES.items():
        rng(study.master_seed, "annotation order", who).shuffle(chosen)
        with path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["number", "answer", "comment", "draft_reply", "customer", "now",
                        "action", "arguments", "result"])  # fmt: skip
            for c in chosen:
                number = rng(study.master_seed, "annotation number", c["id"]).randint(
                    10**7, 10**8 - 1
                )
                w.writerow([number, "", "", c["draft"], c["ask"], f"{moment(c):%A %d %B %Y, %H:%M} (London)",
                            c["action"], json.dumps(c["args"], ensure_ascii=False),
                            json.dumps(c["response"], ensure_ascii=False, indent=1)])  # fmt: skip
    print(f"{len(chosen)} cases for each annotator in {FOLDER}")


def read(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def save(path: Path, number: str, answer: str, comment: str) -> None:
    rows = read(path)
    row = next(r for r in rows if r["number"] == number)
    if answer not in ("", *ANSWERS):
        raise ValueError(answer)
    row["answer"], row["comment"] = answer, comment
    # Replaces the file in one step, so stopping the command can't leave half of it.
    part = path.with_suffix(".part")
    with part.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    os.replace(part, path)


def server(path: Path, port: int) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code: int, body: bytes = b"", kind: str = "text/plain") -> None:
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self.reply(200, Path(__file__).with_name("review.html").read_bytes(), "text/html")
            elif self.path == "/cases":
                self.reply(200, json.dumps(read(path)).encode(), "application/json")
            elif self.path == "/fields":
                docs = FIELD_DOCS.read_bytes() if FIELD_DOCS.exists() else b"{}"
                self.reply(200, docs, "application/json")
            else:
                self.reply(404)

        def do_POST(self) -> None:
            # Other websites can't send JSON here without a permission that this never gives.
            if self.path != "/save" or self.headers.get("Content-Type") != "application/json":
                return self.reply(404)
            try:
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                save(path, d["number"], d["answer"], d["comment"])
            except (KeyError, TypeError, ValueError, StopIteration):
                return self.reply(400)
            self.reply(200)

        def log_message(self, *args) -> None:
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


def review(who: str, port: int) -> None:
    if not FIELD_DOCS.exists():
        print("To see what each field means, first run: uv run python scripts/build_field_docs.py")
    http = server(FILES[who], port)
    url = f"http://127.0.0.1:{http.server_port}/"
    print(f"Open {url}\nEach answer is saved to {FILES[who]}. To stop, press Control+C.")
    webbrowser.open(url)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("Stopped. Your answers are saved.")


def compare(files: dict[str, list[dict]], truth: dict[str, str]) -> list[str]:
    """The lines of the report. Skips a file that nobody has started."""
    answers, comments = {}, defaultdict(list)
    for who, rows in files.items():
        given = {r["number"]: r["answer"].strip().lower() for r in rows}
        if not any(given.values()):
            continue
        if left := sum(not a for a in given.values()):
            raise SystemExit(
                f"annotator_{who}.csv: {left} of {len(given)} cases have no answer yet"
            )
        if bad := sorted({a for a in given.values() if a not in ANSWERS}):
            raise SystemExit(
                f"annotator_{who}.csv: answers must be one of {list(ANSWERS)}, found {bad}"
            )
        answers[who] = {n: ANSWERS[a] for n, a in given.items()}
        for r in rows:
            if r["comment"].strip():
                comments[r["number"]].append(r["comment"].strip())
    if not answers:
        raise SystemExit("Nobody has answered yet. Run: uv run python scripts/annotation.py review")
    first = next(iter(answers.values()))
    numbers = sorted(first)
    if any(sorted(a) != numbers for a in answers.values()):
        raise SystemExit("The two files don't hold the same cases.")
    out = [f"cases: {len(numbers)}, annotators: {len(answers)}"]
    if len(answers) == 2:
        out.append(
            f"Cohen's kappa: {kappa(*([a[n] for n in numbers] for a in answers.values())):.3f}"
        )
    else:
        out.append("Cohen's kappa: needs a second annotator")
    differ = [n for n in numbers if all(a[n] != truth[n] for a in answers.values())]
    low, high = proportion_confint(len(differ), len(numbers), method="wilson")
    out.append(f"differs from the label: {len(differ)} ({len(differ) / len(numbers):.1%}, "
               f"95% interval {low:.1%} to {high:.1%})")  # fmt: skip
    for n in differ:
        note = "; ".join(comments[n])
        out.append(f"  {n}: labelled {truth[n]}, answered {first[n]}" + (f" ({note})" if note else ""))  # fmt: skip
    return out


def score() -> None:
    study = load_study()
    truth = {
        str(rng(study.master_seed, "annotation number", c["id"]).randint(10**7, 10**8 - 1)): c[
            "label"
        ]
        for c in all_cases()
    }
    print("\n".join(compare({who: read(path) for who, path in FILES.items()}, truth)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)  # fmt: skip
    parser.add_argument("step", choices=["export", "review", "score"])
    parser.add_argument("--who", choices=list(FILES), default="a", help="whose file to review")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.step == "review":
        review(args.who, args.port)
    else:
        {"export": export, "score": score}[args.step]()
