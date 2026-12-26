# ruff: noqa: E501
"""Asks a model about every case in every format, and logs each call.

Formats that give the same text for a case share one call. Calls that are
already in the log are skipped, so a run can be stopped and started again.
The test split is refused until it is frozen and the plan is committed.
"""

import argparse
import asyncio
import hashlib

from jevfmt.cli import add_run_options, select
from jevfmt.config import CALLS_DIR, load_study
from jevfmt.dataset import case_state, load_cases, subset
from jevfmt.formats.engine import ABLATION, COMPARED, FORMATS, by_name, name
from jevfmt.judge import body as judge_body
from jevfmt.judge import score as judge_score
from jevfmt.openrouter import Client, read_log, run_all


def log_file(split: str, model: str):
    return CALLS_DIR / f"{split}--{model.replace('/', '--')}.jsonl"


async def run(study, jobs, model, log) -> None:
    client, d = Client(study.runner), study.decision
    is_judge = model == study.llm.judge_model

    async def work(job):
        case, digest, text, formats = job
        record = {"case": case["id"], "hash": digest, "formats": formats, "model": model,
                  "state_chars": len(text)}  # fmt: skip
        try:
            if is_judge:
                out, seconds = await client.post(
                    study.llm.endpoint, judge_body(model, d.question, text)
                )
                score = judge_score(out)
            else:
                question = {"type": "noul", "instructions": d.question}
                out, seconds = await client.post(
                    d.endpoint, {"model": model, "state": text, "questions": {"rule": question}}
                )
                score = out["answers"]["rule"]["noul"]
        except (KeyError, TypeError, ValueError) as error:
            return record | {"error": f"{type(error).__name__}: {error}",
                             "cost": (out.get("usage") or {}).get("cost")}  # fmt: skip
        except RuntimeError as error:
            if type(error) is not RuntimeError:
                raise
            return record | {"error": str(error)}
        usage = out.get("usage") or {}
        return record | {
            "score": score,
            "seconds": round(seconds, 3),
            "cost": usage.get("cost"),
            "input_tokens": usage.get("input_tokens", usage.get("prompt_tokens")),
            "truncated": out.get("truncated"),
            "served": out.get("model"),
        }

    try:
        done, failed = await run_all(jobs, work, log)
        print(f"{done} calls, {failed} failed; ${client.spent:.2f} spent in all")
    finally:
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_run_options(parser)
    parser.add_argument("--split", choices=["development", "test"], default="development")
    parser.add_argument("--model", help="default: the primary model")
    parser.add_argument(
        "--formats", default="all", help="all, compared, ablation, or names joined with commas"
    )
    parser.add_argument("--pairs-per-action", type=int, help="only this many pairs of each action")
    args = parser.parse_args()
    study = load_study()
    model = args.model or study.decision.primary_model
    formats = {"all": FORMATS, "compared": COMPARED, "ablation": ABLATION}.get(
        args.formats
    ) or tuple(by_name(f) for f in args.formats.split(","))
    cases = load_cases(args.split)
    if args.pairs_per_action:
        cases = subset(cases, args.pairs_per_action)
    cases = select(cases, args, study.runner)
    log = log_file(args.split, model)
    have = {(r["case"], r["hash"]) for r in read_log(log) if "score" in r}
    jobs, asked = [], 0
    for case in cases:
        texts: dict[str, list[str]] = {}
        for fmt in formats:
            texts.setdefault(case_state(case, fmt), []).append(name(fmt))
        asked += len(formats)
        for text, names in texts.items():
            digest = hashlib.sha256(text.encode()).hexdigest()[:16]
            if (case["id"], digest) not in have:
                jobs.append((case, digest, text, names))
    print(
        f"{model}: {len(cases)} cases x {len(formats)} formats = {asked}; {len(jobs)} calls to make, "
        f"{sum(len(j[2]) for j in jobs) / 4e6:.1f}M tokens or so"
    )
    if args.live:
        asyncio.run(run(study, jobs, model, log))
    elif jobs:
        print(jobs[0][2])


if __name__ == "__main__":
    main()
