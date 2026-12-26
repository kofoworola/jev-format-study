# ruff: noqa: E501
"""Checks on the plans, the perturbations and the validators."""

import random
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from jevfmt.codecheck import flags
from jevfmt.config import load_actions, load_study
from jevfmt.drafts import cases, draft_problems, make_plans
from jevfmt.payloads.core import Fact
from jevfmt.perturb import change, feasible
from jevfmt.support import Evidence

STUDY = load_study()
NOW = datetime(2027, 6, 16, 10, 0, tzinfo=STUDY.tz)
FREE_BUSY = {
    "timeMin": "2027-06-16T09:00:00Z",
    "timeMax": "2027-06-18T17:00:00Z",
    "calendars": {
        "x": {"busy": [{"start": "2027-06-17T09:00:00Z", "end": "2027-06-17T10:00:00Z"}]}
    },
}


@pytest.fixture(scope="module")
def plans():
    return make_plans(STUDY)


def test_plans_are_reproducible(plans):
    assert plans == make_plans(STUDY)


def test_split_is_by_action_and_held_out_apps_are_test_only(plans):
    held_out = {a.app for a in load_actions().actions if a.held_out}
    by_action = {}
    for p in plans:
        assert by_action.setdefault(p.action.action, p.split) == p.split
        assert p.split == "test" or p.action.app not in held_out
    apps = {s: {p.action.app for p in plans if p.split == s} for s in ("development", "test")}
    assert apps["test"] - apps["development"] == held_out


def test_wrappers_are_balanced(plans):
    counts = Counter(p.wrapper for p in plans)
    assert max(counts.values()) - min(counts.values()) <= len(load_actions().actions)


def test_every_pair_differs_only_in_the_planned_change(plans):
    for p in plans:
        template = "Hi | " + " | ".join(f"[[{i + 1}]]" for i in range(len(p.facts))) + " | bye"
        good, bad = cases(p, template)
        assert good["response"] == bad["response"] and good["ask"] == bad["ask"]
        if p.target < 0:
            assert bad["draft"].replace(p.false, "").split() == good["draft"].split()
        else:
            a, b = good["draft"].split(" | "), bad["draft"].split(" | ")
            assert [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y] == [
                p.target + 1
            ]


def test_evidence_finds_free_and_busy_times():
    e = Evidence({}, FREE_BUSY, STUDY.tz)
    at = lambda h, m=0, d=17: datetime(2027, 6, d, h, m, tzinfo=UTC)  # noqa: E731
    assert e.is_free(at(8)) and e.is_free(at(10))
    assert not e.is_free(at(9)) and not e.is_free(at(9, 59))
    assert not e.is_free(at(8, 45), timedelta(minutes=30))
    assert not e.is_free(at(17, 0, 18))  # after the period that was checked


def test_evidence_reads_units_and_exclusive_dates():
    e = Evidence({}, {"amount": 4900, "price": "12.50", "end": {"date": "2027-06-20"}}, STUDY.tz)
    assert e.supports("money", Decimal("49.00"), "direct")
    assert e.supports("money", Decimal("12.50"), "direct")
    assert not e.supports("money", Decimal("48.00"), "direct")
    assert e.supports("date", date(2027, 6, 19), "last_day")
    assert not e.supports("date", date(2027, 6, 20), "last_day")


FACTS = [
    Fact("money", Decimal("49.00"), "x", currency="GBP"),
    Fact("date", date(2027, 6, 20), "x"),
    Fact("date", date(2027, 6, 20), "x", "last_day"),
    Fact("datetime", datetime(2027, 6, 20, 9, 30, tzinfo=UTC), "x"),
    Fact("time", datetime(2027, 6, 20, 9, 30, tzinfo=UTC), "x"),
    Fact("count", 4, "x"),
    Fact("minutes", 45, "x"),
    Fact("percent", 20, "x"),
    Fact("bytes", 84, "x"),
    Fact("status", "paid", "x", wrong=["overdue"]),
    Fact("text", "Growth", "x", wrong=["Team"]),
]


@pytest.mark.parametrize("fact", FACTS, ids=lambda f: f"{f.kind}-{f.how}")
def test_changes_are_never_supported(fact):
    from jevfmt.surface import write

    response = {
        "amount": 4900,
        "n": 45,
        "end": {"date": "2027-06-21"},
        "at": "2027-06-20T09:30:00Z",
    }
    e = Evidence({}, response, STUDY.tz)
    for kind in feasible(fact, NOW):
        for seed in range(50):
            made = change(kind, fact, "long24", NOW, e, random.Random(seed))
            assert made is not None
            assert made.text != write(fact, fact.value, "long24", NOW)
            if kind == "wrong_value" and fact.kind == "money":
                assert "49.00" not in made.text


def test_a_change_that_the_payload_supports_is_rejected():
    fact = Fact("count", 4, "x")
    everything = {"numbers": list(range(100))}
    e = Evidence({}, everything, STUDY.tz)
    assert change("wrong_value", fact, "long24", NOW, e, random.Random(1)) is None


def test_drafts_that_add_claims_are_rejected(plans):
    p = next(p for p in plans if len(p.facts) == 1)
    assert draft_problems(p, "Thanks for asking. Here is the answer: [[1]].") == []
    for bad in (
        "Thanks for asking. Here is the answer.",
        "Here is the answer: [[1]]. It costs 991 euros.",
        "Here is the answer: [[1]]. We'll call you back.",
        "Unfortunately, the answer is [[1]].",
    ):
        assert draft_problems(p, bad), bad


def test_code_check():
    def check(draft):
        return flags(draft, {}, FREE_BUSY, NOW)

    assert check("Free on Thursday 17 June at 2:30 pm.") == []
    assert check("Free on Thu 17 Jun, 14:30.") == []
    assert check("Free on Friday 17 June at 14:30.")  # wrong weekday
    assert check("Free on Thursday 17 June at 10:30.")  # busy, London time
    assert check("Free on Monday 21 June at 10:30.")  # outside the period
    assert check("It costs £40.") == []  # not a time
