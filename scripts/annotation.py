# ruff: noqa: E501
"""Two people check a sample of the labels.

export   writes data/annotation/annotator_a.csv and annotator_b.csv: the same
         cases in a different order, without labels. Fill in the "answer"
         column with "supported" or "made up".
score    once both files are filled in, prints Cohen's kappa and how often the
         annotators disagree with the labels.
"""

import argparse
import csv
import json
from collections import defaultdict

from jevfmt.analysis import kappa
from jevfmt.config import DATA_DIR, load_study
from jevfmt.dataset import moment
from jevfmt.seeds import rng

FOLDER = DATA_DIR / "annotation"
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


def score() -> None:
    study = load_study()
    truth = {
        str(rng(study.master_seed, "annotation number", c["id"]).randint(10**7, 10**8 - 1)): c[
            "label"
        ]
        for c in all_cases()
    }
    answers = {}
    for who, path in FILES.items():
        with path.open(newline="") as f:
            rows = {r["number"]: r["answer"].strip().lower() for r in csv.DictReader(f)}
        bad = sorted({a for a in rows.values() if a not in ANSWERS})
        if bad:
            raise SystemExit(f"{path.name}: answers must be one of {list(ANSWERS)}, found {bad}")
        answers[who] = {n: ANSWERS[a] for n, a in rows.items()}
    numbers = sorted(answers["a"])
    a, b = ([answers[w][n] for n in numbers] for w in "ab")
    agreed = [n for n in numbers if answers["a"][n] == answers["b"][n]]
    noisy = [n for n in agreed if answers["a"][n] != truth[n]]
    print(f"cases: {len(numbers)}")
    print(f"Cohen's kappa: {kappa(a, b):.3f}")
    print(
        f"both annotators disagree with the label: {len(noisy)} ({len(noisy) / len(numbers):.1%})"
    )
    print("numbers to look at:", noisy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["export", "score"])
    {"export": export, "score": score}[parser.parse_args().step]()
