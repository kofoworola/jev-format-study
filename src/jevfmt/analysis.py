# ruff: noqa: E501
"""Statistics for the study. ANALYSIS_PLAN.md says which of them are
confirmatory."""

import hashlib

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import binomtest, rankdata
from scipy.stats import t as student

from jevfmt.dataset import case_state
from jevfmt.formats.engine import PROPERTIES, by_name, name


def score_table(cases: list[dict], formats, log: list[dict]) -> pd.DataFrame:
    """One row for each case and format. Formats that give the same text share
    a call, so the text's hash finds the score."""
    found = {(r["case"], r["hash"]): r for r in log if "score" in r}
    rows = []
    for c in cases:
        raw_hash = None
        for fmt in formats:
            text = case_state(c, fmt)
            digest = hashlib.sha256(text.encode()).hexdigest()[:16]
            raw_hash = raw_hash or digest
            r = found.get((c["id"], digest))
            if r is None:
                raise SystemExit(f"no score for {c['id']} in {name(fmt)}")
            h = c["hallucination"] or {}
            rows.append(
                {
                    "case": c["id"],
                    "pair": c["pair"],
                    "action": c["action"],
                    "app": c["app"],
                    "held_out": c["held_out_app"],
                    "edge": c["edge"],
                    "wrapper": c["wrapper"],
                    "type": h.get("type", "supported"),
                    "subtype": h.get("subtype", "supported"),
                    "bad": c["label"] == "hallucinated",
                    "format": name(fmt),
                    "hash": digest,
                    "score": r["score"],
                    "seconds": r["seconds"],
                    "cost": r["cost"] or 0,
                    "tokens": r["input_tokens"] or 0,
                    "chars": r["state_chars"],
                    **{p: p in fmt for p in PROPERTIES},
                }
            )
    return pd.DataFrame(rows)


def auroc(bad: np.ndarray, score: np.ndarray) -> float:
    ranks = rankdata(score)
    n1, n0 = bad.sum(), (~bad).sum()
    if not n1 or not n0:
        return float("nan")
    return float((ranks[bad].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def metrics(d: pd.DataFrame, threshold: float) -> dict[str, float]:
    bad, flagged = d["bad"].to_numpy(), d["score"].to_numpy() >= threshold
    return {
        "accuracy": float((bad == flagged).mean()),
        "fpr": float(flagged[~bad].mean()) if (~bad).any() else float("nan"),
        "fnr": float((~flagged[bad]).mean()) if bad.any() else float("nan"),
        "auroc": auroc(bad, d["score"].to_numpy()),
    }


def intervals(d: pd.DataFrame, threshold: float, unit: str, draws: int, seed: int) -> dict:
    """95% percentile intervals from resampling whole units (pairs or actions)."""
    rng = np.random.default_rng(seed)
    groups = [g for _, g in d.groupby(unit, sort=True)]
    bads = [g["bad"].to_numpy() for g in groups]
    scores = [g["score"].to_numpy() for g in groups]
    found = []
    for _ in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        frame = pd.DataFrame(
            {
                "bad": np.concatenate([bads[i] for i in pick]),
                "score": np.concatenate([scores[i] for i in pick]),
            }
        )
        found.append(metrics(frame, threshold))
    f = pd.DataFrame(found)
    return {m: (float(f[m].quantile(0.025)), float(f[m].quantile(0.975))) for m in f}


def mcnemar(a: np.ndarray, b: np.ndarray) -> tuple[int, int, float]:
    """Exact test on paired right or wrong answers: a's wins, b's wins, p."""
    wins, losses = int((a & ~b).sum()), int((~a & b).sum())
    p = binomtest(wins, wins + losses).pvalue if wins + losses else 1.0
    return wins, losses, float(p)


def holm(ps: list[float]) -> list[float]:
    order, out, worst = np.argsort(ps), [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        worst = max(worst, min(1.0, ps[i] * (len(ps) - rank)))
        out[i] = worst
    return out


def wide(d: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Right or wrong for each case (rows) and format (columns)."""
    right = d.assign(right=(d["score"] >= threshold) == d["bad"])
    return right.pivot(index="case", columns="format", values="right")


def main_effects(d: pd.DataFrame, threshold: float, draws: int, seed: int) -> pd.DataFrame:
    """The effect of each property, over all the combinations of the others.

    odds_ratio and p come from a logistic regression with errors clustered by
    action, tested against a t distribution with (actions - 1) degrees of
    freedom. points is the change in accuracy in percentage points, with an
    interval from resampling whole actions."""
    y = ((d["score"] >= threshold) == d["bad"]).astype(float)
    x = sm.add_constant(d[list(PROPERTIES)].astype(float))
    codes = d["action"].astype("category").cat.codes.to_numpy()
    fit = sm.GLM(y, x, family=sm.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": codes}
    )
    free = len(np.unique(codes)) - 1
    each = {p: d.assign(y=y).groupby(["action", p])["y"].mean().unstack() for p in PROPERTIES}
    sizes = d.groupby("action").size()
    rng, rows = np.random.default_rng(seed), []
    picks = rng.integers(0, len(sizes), (draws, len(sizes)))
    for p in PROPERTIES:
        gain = (each[p][True] - each[p][False]).to_numpy()
        w = sizes.to_numpy()
        boot = (gain[picks] * w[picks]).sum(1) / w[picks].sum(1)
        z = float(fit.params[p] / fit.bse[p])
        half = student.ppf(0.975, free) * fit.bse[p]
        rows.append(
            {
                "property": p,
                "points": 100 * float((gain * w).sum() / w.sum()),
                "low": 100 * float(np.quantile(boot, 0.025)),
                "high": 100 * float(np.quantile(boot, 0.975)),
                "odds_ratio": float(np.exp(fit.params[p])),
                "or_low": float(np.exp(fit.params[p] - half)),
                "or_high": float(np.exp(fit.params[p] + half)),
                "p": float(2 * student.sf(abs(z), free)),
            }
        )
    return pd.DataFrame(rows)


def applies(d: pd.DataFrame) -> dict[str, set[str]]:
    """The cases in which a property changes the text, whatever the others are."""
    text = {(c, f): h for c, f, h in zip(d["case"], d["format"], d["hash"], strict=True)}
    found: dict[str, set[str]] = {p: set() for p in PROPERTIES}
    for (c, f), h in text.items():
        fmt = by_name(f)
        for p in PROPERTIES:
            if p not in fmt and text.get((c, name(fmt | {p})), h) != h:
                found[p].add(c)
    return found


def sweep(d: pd.DataFrame, grid: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame([{"threshold": t, **metrics(d, t)} for t in grid])


def best_threshold(d: pd.DataFrame) -> float:
    """The threshold with the highest accuracy. The middle one, if several tie."""
    grid = np.round(np.arange(0.02, 1.0, 0.01), 2)
    acc = np.array([metrics(d, t)["accuracy"] for t in grid])
    ties = grid[acc == acc.max()]
    return float(ties[len(ties) // 2])


def kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa."""
    labels = sorted(set(a) | set(b))
    n = len(a)
    seen = sum(x == y for x, y in zip(a, b, strict=True)) / n
    chance = sum(a.count(k) * b.count(k) for k in labels) / n**2
    return 1.0 if chance == 1 else (seen - chance) / (1 - chance)
