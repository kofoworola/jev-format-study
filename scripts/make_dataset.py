"""Writes the labelled cases to data/development.jsonl and data/test.jsonl.

The payloads, the labels and the wrong values are built in code. A language
model only writes the wording of each reply around placeholders. A dry run
prints prompts and calls nothing.
"""

import argparse
import asyncio
import json
from collections import Counter

from jevfmt.cli import add_run_options, select
from jevfmt.config import CALLS_DIR, DATA_DIR, load_study
from jevfmt.drafts import SYSTEM, cases, draft_problems, make_plans, prompt
from jevfmt.openrouter import Client, read_log, run_all

LOG = CALLS_DIR / "drafts.jsonl"


async def write_drafts(study, plans) -> None:
    client = Client(study.runner)

    async def work(plan):
        shown = json.dumps(plan.payload.response, ensure_ascii=False)
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt(plan, shown)},
        ]
        record = {"pair": plan.id, "model": study.llm.draft_model, "cost": 0.0, "attempts": 0}
        while record["attempts"] < 4:
            record["attempts"] += 1
            body = {
                "model": study.llm.draft_model,
                "messages": messages,
                "max_tokens": 2000,
                "reasoning": {"effort": "low"},
            }
            try:
                out, seconds = await client.post(study.llm.endpoint, body)
            except RuntimeError as error:
                if type(error) is not RuntimeError:
                    raise
                return record | {"error": str(error)}
            record["cost"] += out["usage"].get("cost") or 0
            record["served"] = out.get("model")
            text = (out["choices"][0]["message"]["content"] or "").strip()
            found = draft_problems(plan, text)
            if not found:
                return record | {"template": text, "seconds": round(seconds, 2)}
            messages = messages[:2] + [
                {"role": "assistant", "content": text or "(empty)"},
                {"role": "user", "content": "Write it again: " + "; ".join(found) + "."},
            ]
        return record | {"error": f"rejected: {found}", "last": text}

    try:
        print(await run_all(plans, work, LOG), f"spent so far ${client.spent:.2f}")
    finally:
        await client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_run_options(parser)
    args = parser.parse_args()
    study = load_study()
    plans = make_plans(study)
    for split in ("development", "test"):
        mine = [p for p in plans if p.split == split]
        print(split, len(mine), "pairs", dict(Counter(p.kind for p in mine)))
    spread = plans[:: len(plans) // study.runner.dry_run_cases]  # A few from across the plan.
    chosen = select(plans if args.live and args.limit is None else spread, args, study.runner)
    if not args.live:
        for p in chosen:
            shown = json.dumps(p.payload.response, ensure_ascii=False)
            print(f"\n--- {p.id} ({p.kind}: {p.false!r})\n{prompt(p, shown)[-700:]}")
        return
    have = {r["pair"] for r in read_log(LOG) if "template" in r}
    asyncio.run(write_drafts(study, [p for p in chosen if p.id not in have]))
    templates = {r["pair"]: r["template"] for r in read_log(LOG) if "template" in r}
    missing = [p.id for p in plans if p.id not in templates]
    if missing:
        print(f"{len(missing)} drafts are missing, so the dataset isn't written: {missing[:5]}")
        return
    DATA_DIR.mkdir(exist_ok=True)
    for split in ("development", "test"):
        rows = [c for p in plans if p.split == split for c in cases(p, templates[p.id])]
        with (DATA_DIR / f"{split}.jsonl").open("w") as f:
            f.writelines(json.dumps(c, ensure_ascii=False) + "\n" for c in rows)
        print(split, len(rows), "cases")


if __name__ == "__main__":
    main()
