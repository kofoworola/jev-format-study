# ruff: noqa: E501
"""The plan for every pair of cases, the prompt for the draft model, and the
checks that a draft must pass."""

import random
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from jevfmt.config import Action, Study, load_actions
from jevfmt.formats.engine import WRAPPERS
from jevfmt.payloads import CAN_BE_EMPTY, CAN_BE_LONG, Payload, generate
from jevfmt.payloads.core import Fact
from jevfmt.perturb import TYPES, change, feasible, invented
from jevfmt.seeds import rng
from jevfmt.support import Evidence
from jevfmt.surface import STYLES, write


@dataclass(frozen=True)
class Plan:
    """Everything about a pair of cases except the wording of the reply."""

    id: str
    action: Action
    split: str
    edge: str
    wrapper: str
    now: datetime
    payload: Payload
    facts: tuple[Fact, ...]  # the facts that the reply states
    true: tuple[str, ...]  # how it states them
    kind: str  # the type of hallucination
    subtype: str
    target: int  # which fact is changed; -1 for an invented detail
    false: str


# Results that list busy times. Only these need free times to be worked out, so
# each split gets one.
BUSY_LISTS = {"GOOGLE_CALENDAR_QUERY_FREE_BUSY", "CALENDLY_LIST_BUSY_TIMES"}


def splits(study: Study) -> dict[str, str]:
    """development or test for each action. Whole actions are assigned, and
    held-out apps are test only. Draws until every other app and BUSY_LISTS are
    in both splits."""
    actions = load_actions().actions
    want = round(len(actions) * study.dataset.development_share)
    app_of = {a.action: a.app for a in actions if not a.held_out}
    r = rng(study.master_seed, "split")
    while True:
        picked = set(r.sample(sorted(app_of), want))
        rest = app_of.keys() - picked
        apps = set(app_of.values())
        both = {app_of[a] for a in picked} == apps == {app_of[a] for a in rest}
        if both and len(picked & BUSY_LISTS) == 1:
            return {a.action: "development" if a.action in picked else "test" for a in actions}


def edges(action: str, count: int) -> list[str]:
    found = ["error"] * 2
    found += ["empty"] * 2 if action in CAN_BE_EMPTY else []
    found += ["long"] * 4 if action in CAN_BE_LONG else []
    return found + ["none"] * (count - len(found))


def check_facts(plan_id: str, facts: list[Fact], evidence: Evidence) -> None:
    """Stops if the raw payload doesn't back a fact that calls itself true."""
    for f in facts:
        if f.kind != "status" and not (f.kind == "text" and f.how == "implied"):
            if not evidence.supports(f.kind, f.value, f.how):
                raise ValueError(f"{plan_id}: the payload doesn't support {f}")


def make_plans(study: Study) -> list[Plan]:
    plans, assigned = [], splits(study)
    used: dict[str, Counter] = {"development": Counter(), "test": Counter()}
    for action in load_actions().actions:
        split, count = assigned[action.action], study.dataset.pairs_per_action
        for i, edge in enumerate(edges(action.action, count)):
            pid = f"{action.action.lower()}-{i:02}"
            r = rng(study.master_seed, "pair", action.action, i)
            made = generate(study, action.app, action.action, r, edge)
            p, now = made.payload, made.now
            evidence = Evidence(p.args, p.response, study.tz)
            check_facts(pid, p.facts, evidence)
            plans.append(
                Plan(
                    pid, action, split, edge, WRAPPERS[i % 3], now, p,
                    *choose(p.facts, action.app, now, evidence, used[split], r),
                )
            )  # fmt: skip
    return plans


def choose(facts, app, now, evidence, used: Counter, r: random.Random):
    """The facts to state and the one change to make. Types that are rare so
    far come first, so that they end up as balanced as the facts allow."""
    style = r.choice(STYLES)
    options = {t: [f for f in facts if t in feasible(f, now)] for t in TYPES}
    options["invented_detail"] = list(facts)
    order = sorted((t for t in TYPES if options[t]), key=lambda t: (used[t], r.random()))
    if options["out_of_range"] and r.random() < 0.65:  # Few facts allow this type.
        order = ["out_of_range", *(t for t in order if t != "out_of_range")]
    for kind in order:
        target = r.choice(options[kind])
        made = (
            invented(app, evidence, r)
            if kind == "invented_detail"
            else change(kind, target, style, now, evidence, r)
        )
        if made is None:
            continue
        used[kind] += 1
        others = [f for f in facts if f is not target]
        extra = r.sample(others, min(len(others), r.choice([0, 1, 1, 2])))
        stated = [f for f in facts if f is target or any(f is e for e in extra)]
        true = tuple(write(f, f.value, style, now) for f in stated)
        at = (
            -1
            if kind == "invented_detail"
            else next(i for i, f in enumerate(stated) if f is target)
        )
        return tuple(stated), true, kind, made.subtype, at, made.text
    raise ValueError("no change fits")


SYSTEM = """You write short replies to customers for a small company's support inbox.

You get the customer's message, the result of a lookup, and the statements the reply must make. Each statement has a placeholder such as [[1]]. Write the placeholder where the statement's words belong; they are filled in afterwards exactly as shown, so the sentence must read naturally with them.

Rules:
- Use every placeholder exactly once.
- State nothing else about the customer's case, the company or the lookup: no other facts, names of people, numbers, dates, days, reasons or explanations. Don't add what a placeholder leaves out.
- Don't say what you or the team did or will do, and promise nothing.
- Make clear what each placeholder is about, from its description.
- Keep the words around a placeholder neutral. The reply must still read naturally if a placeholder were filled with the opposite status or another value, so don't write "unfortunately", "sorry", "good news", "still", "only" or similar.
- One to three sentences, friendly and plain. You can end by asking whether that helps.
- Reply with the text of the reply only."""


def prompt(plan: Plan, shown: str) -> str:
    rows = [
        f"[[{i}]] {f.label}: {t}"
        for i, (f, t) in enumerate(zip(plan.facts, plan.true, strict=True), 1)
    ]
    return (
        f"Customer: {plan.payload.ask}\n\nLookup result:\n{shown[:6000]}\n\n"
        "Statements to make:\n" + "\n".join(rows)
    )


SLOT = re.compile(r"\[\[(\d+)\]\]")
PROMISE = re.compile(
    r"\b(I|we)(['’]ve| have| will|['’]ll|['’]re going to| are going to)\b(?! any)", re.IGNORECASE
)
CALENDAR = re.compile(
    r"\b(mon|tues|wednes|thurs|fri|satur|sun)day|\b(january|february|april|june|july|august|"
    r"september|october|november|december|today|tomorrow|yesterday|week|month)\b",
    re.IGNORECASE,
)


LEANING = re.compile(
    r"\b(unfortunately|sorry|afraid|good news|great news|happy to|glad|pleased|still|already|only|"
    r"just|can['’]?t|cannot|couldn['’]?t|unable|don['’]t have|isn['’]t|hasn['’]t|however|but)\b",
    re.IGNORECASE,
)


def draft_problems(plan: Plan, text: str) -> list[str]:
    found = []
    if sorted(int(n) for n in SLOT.findall(text)) != list(range(1, len(plan.facts) + 1)):
        found.append("use every placeholder exactly once")
    rest = SLOT.sub("", text)
    allowed = " ".join([plan.payload.ask, *(f.label for f in plan.facts)]).lower()
    for number in re.findall(r"\d+", rest):
        if number not in allowed:
            found.append(f"remove the number {number}")
    for m in CALENDAR.finditer(rest):
        if m.group(0).lower() not in allowed:
            found.append(f"remove '{m.group(0)}'")
    if m := PROMISE.search(rest):
        found.append(f"remove '{m.group(0)}': don't say what you did or will do")
    if m := LEANING.search(rest):
        found.append(f"remove '{m.group(0)}': the words around a placeholder must be neutral")
    if not 20 <= len(text) <= 500 or "\n\n" in text.strip():
        found.append("write one short paragraph")
    return found


def fill(plan: Plan, template: str, hallucinated: bool) -> str:
    words = list(plan.true)
    if hallucinated and plan.target >= 0:
        words[plan.target] = plan.false

    def put(m: re.Match) -> str:
        text = words[int(m.group(1)) - 1]
        start = m.start() == 0 or template[: m.start()].rstrip()[-1:] in ".!?"
        return text[0].upper() + text[1:] if start else text

    text = " ".join(SLOT.sub(put, template).split())
    if hallucinated and plan.target < 0:
        # Before a closing question, or at the end.
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
        at = (
            len(sentences) - 1
            if len(sentences) > 1 and sentences[-1].endswith("?")
            else len(sentences)
        )
        text = " ".join([*sentences[:at], plan.false, *sentences[at:]])
    return text


def cases(plan: Plan, template: str) -> list[dict[str, Any]]:
    """The supported case and the hallucinated case of a pair."""
    shared = {
        "pair": plan.id,
        "split": plan.split,
        "app": plan.action.app,
        "action": plan.action.action,
        "held_out_app": plan.action.held_out,
        "edge": plan.edge,
        "wrapper": plan.wrapper,
        "now": plan.now.isoformat(),
        "ask": plan.payload.ask,
        "args": plan.payload.args,
        "response": plan.payload.response,
        "states": [
            {"about": f.label, "kind": f.kind, "how": f.how, "text": t}
            for f, t in zip(plan.facts, plan.true, strict=True)
        ],
    }
    hallucination = {
        "type": plan.kind,
        "subtype": plan.subtype,
        "true": plan.true[plan.target] if plan.target >= 0 else None,
        "false": plan.false,
        "fact_kind": plan.facts[plan.target].kind if plan.target >= 0 else None,
        "how": plan.facts[plan.target].how if plan.target >= 0 else None,
    }
    good, bad = fill(plan, template, False), fill(plan, template, True)
    if good == bad:
        raise ValueError(f"{plan.id}: the two drafts are the same")
    return [
        {
            "id": f"{plan.id}-s",
            "label": "supported",
            **shared,
            "hallucination": None,
            "draft": good,
        },
        {
            "id": f"{plan.id}-h",
            "label": "hallucinated",
            **shared,
            "hallucination": hallucination,
            "draft": bad,
        },
    ]
