# ruff: noqa: E501
"""Compares one annotator's answers with the labels and with the models' decisions.

Writes the tables behind "Do the labels hold up?" in REPORT.md. It calls no model.
If annotator_<letter>_initial.csv exists, the tables use those initial answers, and
the final assessment is only counted.
"""

import argparse
import json

import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

from annotation import ANSWERS, FOLDER, all_cases, read
from jevfmt.analysis import mcnemar
from jevfmt.config import ROOT, load_study
from jevfmt.seeds import rng

FORMATS = ["raw", "readable", "clean+lines+readable+split+implied+times"]
CALLS = ROOT / "results" / "calls"
OUT = ROOT / "results" / "label_check"


def main(who: str) -> None:
    study = load_study()
    cases = {
        str(rng(study.master_seed, "annotation number", c["id"]).randint(10**7, 10**8 - 1)): c
        for c in all_cases()
    }
    given = read(FOLDER / f"annotator_{who}.csv")
    initial = FOLDER / f"annotator_{who}_initial.csv"
    if initial.exists():
        left = [i for i, r in enumerate(given, 1)
                if ANSWERS.get(r["answer"]) != cases[r["number"]]["label"]]  # fmt: skip
        low, high = proportion_confint(len(left), len(given), method="wilson")
        print(f"final assessment: {len(left)} differ, cases {left} "
              f"({len(left) / len(given):.1%}, 95% interval {low:.1%} to {high:.1%})")  # fmt: skip
        first = {r["number"]: r["answer"] for r in read(initial)}
        given = [r | {"answer": first[r["number"]]} for r in given]
    rows = []
    for position, r in enumerate(given, 1):
        if not r["answer"]:
            raise SystemExit(f"annotator_{who}.csv: case {position} has no answer yet")
        c = cases[r["number"]]
        rows.append({"position": position, "case": c["id"], "split": c["split"],
                     "type": (c["hallucination"] or {}).get("type", "supported"),
                     "label": c["label"], "answer": ANSWERS[r["answer"]]})  # fmt: skip
    d = pd.DataFrame(rows)
    d["agrees"] = d["label"] == d["answer"]
    differ = int((~d["agrees"]).sum())
    low, high = proportion_confint(differ, len(d), method="wilson")
    print(f"{len(d)} cases ({(d['split'] == 'test').sum()} test), {differ} differ "
          f"({differ / len(d):.1%}, 95% interval {low:.1%} to {high:.1%})")  # fmt: skip
    types = d.groupby("type")["agrees"].agg(agrees="sum", cases="count").reset_index()

    bad = (d["answer"] == "hallucinated").to_numpy()
    models = []
    names = sorted({p.stem.split("--", 1)[1] for p in CALLS.glob("test--*.jsonl")})
    for name in names:
        scores = {}
        for split in ("development", "test"):
            for line in (CALLS / f"{split}--{name}.jsonl").open():
                call = json.loads(line)
                if call.get("score") is not None:
                    scores |= {(call["case"], f): call["score"] for f in call["formats"]}
        if any((c, f) not in scores for c in d["case"] for f in FORMATS):
            continue  # The judge didn't score every case.
        right = {
            f: (np.array([scores[c, f] for c in d["case"]]) >= study.decision.threshold) == bad
            for f in FORMATS
        }
        for f in FORMATS:
            fixed, broke, p = mcnemar(right[f], right["raw"])
            models.append({"model": name, "format": f, "matches": int(right[f].sum()),
                           "share": round(right[f].mean(), 4), "fixed": fixed, "broke": broke, "p": p})  # fmt: skip

    OUT.mkdir(parents=True, exist_ok=True)
    models = pd.DataFrame(models)
    d[~d["agrees"]].drop(columns="agrees").to_csv(OUT / f"differ_{who}.csv", index=False)
    types.to_csv(OUT / f"by_type_{who}.csv", index=False)
    models.to_csv(OUT / f"models_{who}.csv", index=False)
    print(types.to_string(index=False), models.to_string(index=False), sep="\n\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--who", default="a", help="the letter in the annotator's file name")
    main(parser.parse_args().who)
