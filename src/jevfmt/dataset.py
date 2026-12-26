# ruff: noqa: E501
"""Reads the cases, and guards the test set."""

import hashlib
import json
import subprocess
from datetime import datetime
from functools import cache
from pathlib import Path

from jevfmt.config import DATA_DIR, ROOT, load_study
from jevfmt.formats import rules_for
from jevfmt.formats.engine import render, state
from jevfmt.seeds import rng

FROZEN = DATA_DIR / "FROZEN.json"
PLAN = ROOT / "ANALYSIS_PLAN.md"
# Nothing here may change between the freeze and the test run.
LOCKED = ("ANALYSIS_PLAN.md", "data/FROZEN.json", "data/test.jsonl", "config", "src/jevfmt/formats")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_frozen() -> None:
    """Stops unless the test set is the frozen one and the plan is committed."""
    if not (FROZEN.exists() and PLAN.exists()):
        raise SystemExit("The test set isn't frozen, or ANALYSIS_PLAN.md is missing.")
    if json.loads(FROZEN.read_text())["test_sha256"] != sha256(DATA_DIR / "test.jsonl"):
        raise SystemExit("data/test.jsonl isn't the frozen test set.")
    for path in LOCKED:
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", path], cwd=ROOT, capture_output=True
        )
        changed = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", path], cwd=ROOT)
        if tracked.returncode or changed.returncode:
            raise SystemExit(f"{path} isn't committed, or it changed since the last commit.")


def load_cases(split: str) -> list[dict]:
    if split == "test":
        check_frozen()
    with (DATA_DIR / f"{split}.jsonl").open() as f:
        return [json.loads(line) for line in f]


def subset(cases: list[dict], pairs: int) -> list[dict]:
    """Both cases of this many pairs from each action, chosen by the seed."""
    by_action: dict[str, set[str]] = {}
    for c in cases:
        by_action.setdefault(c["action"], set()).add(c["pair"])
    seed = load_study().master_seed
    chosen = {
        p
        for a, names in by_action.items()
        for p in rng(seed, "subset", a).sample(sorted(names), pairs)
    }
    return [c for c in cases if c["pair"] in chosen]


@cache
def zone():
    return load_study().tz


def moment(case: dict) -> datetime:
    return datetime.fromisoformat(case["now"]).astimezone(zone())


def case_state(case: dict, fmt: frozenset[str]) -> str:
    """What a model reads for this case in this format."""
    now = moment(case)
    shown = render(case["action"], case["args"], case["response"], case["wrapper"], now,
                   rules_for(case["app"]), fmt)  # fmt: skip
    return state(case["ask"], shown, case["draft"], now)
