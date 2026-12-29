import random

import pytest

from jevfmt.config import SCHEMAS_DIR, load_actions, load_study
from jevfmt.payloads import CAN_BE_EMPTY, CAN_BE_LONG, GENERATORS, generate
from jevfmt.schema import load_schema, problems

STUDY = load_study()
ACTIONS = load_actions().actions
CASES = [
    (a, e)
    for a in ACTIONS
    for e in ("none", "empty", "long")
    if e == "none" or a.action in {"empty": CAN_BE_EMPTY, "long": CAN_BE_LONG}[e]
]


def test_every_action_has_a_generator():
    assert GENERATORS.keys() == {a.action for a in ACTIONS}


@pytest.mark.parametrize(("action", "edge"), CASES, ids=lambda x: getattr(x, "action", x))
def test_payloads_are_valid_and_reproducible(action, edge):
    # HubSpot's schemas aren't in the repository. build_schemas.py --app hubspot makes them.
    absent = action.app == "hubspot" and not (SCHEMAS_DIR / "hubspot").exists()
    schema = None if absent else load_schema(action.app, action.action)
    for seed in range(40):
        made = generate(STUDY, action.app, action.action, random.Random(seed), edge)
        assert absent or problems(made.payload.response, schema) == [], seed
        again = generate(STUDY, action.app, action.action, random.Random(seed), edge)
        assert made == again
        assert made.payload.facts
        for fact in made.payload.facts:
            assert fact.value not in fact.wrong, fact
            if fact.kind in ("status", "text"):
                assert fact.wrong, fact


def test_payloads_vary():
    a, b = (generate(STUDY, "stripe", "STRIPE_LIST_INVOICES", random.Random(s)) for s in (1, 2))
    assert a.payload.response != b.payload.response
