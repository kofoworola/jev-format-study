import copy
import json
import re
from decimal import Decimal

import pytest

from jevfmt.config import FIXTURES_DIR, SCHEMAS_DIR, load_actions, load_specs
from jevfmt.schema import load_schema, problems

ACTIONS = {a.action: a for a in load_actions().actions}
FIXTURES = {
    str(p.relative_to(FIXTURES_DIR)): json.loads(p.read_text())
    for p in sorted(FIXTURES_DIR.glob("*/*/*.json"))
}
# Placeholder values from the providers' example responses, and a value that
# only repeats its key.
PLACEHOLDER = re.compile(
    r"octo.?cat|octo-org|hello-world|aeroedit|obj_123|jenny rosen|ciaran|sam miller|1234567890"
    r'|"(\w+)": "\1"',
    re.I,
)

every_fixture = pytest.mark.parametrize("path", FIXTURES)


def strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)
    elif isinstance(node, str):
        yield node


def find(node, key):
    """Every object under node that has key."""
    if isinstance(node, dict):
        if key in node:
            yield node
        node = list(node.values())
    if isinstance(node, list):
        for value in node:
            yield from find(value, key)


def test_every_action_has_a_fixture_and_a_known_spec():
    assert {f["action"] for f in FIXTURES.values()} == ACTIONS.keys()
    assert {a.spec for a in ACTIONS.values()} <= load_specs().keys()


def test_held_out_apps():
    assert {a.app for a in ACTIONS.values() if a.held_out} == {"calcom", "paddle", "intercom"}


@every_fixture
def test_path_matches_contents(path):
    item = FIXTURES[path]
    action, number = item["id"].split("/")
    assert path == f"{ACTIONS[action].app}/{action}/{number}.json"
    assert action == item["action"]


@every_fixture
def test_matches_published_structure(path):
    action = ACTIONS[FIXTURES[path]["action"]]
    if action.app == "hubspot" and not (SCHEMAS_DIR / "hubspot").exists():
        pytest.skip("to test this, run build_schemas.py --app hubspot")
    assert problems(FIXTURES[path]["response"], load_schema(action.app, action.action)) == []


@every_fixture
def test_has_no_placeholder_values(path):
    assert not PLACEHOLDER.search(json.dumps(FIXTURES[path]["response"]))


@every_fixture
def test_email_addresses_are_made_up(path):
    for text in strings(FIXTURES[path]):
        for domain in re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", text):
            # github.com is the no-reply committer; google.com is a calendar ID.
            assert domain.endswith(".example") or domain in ("github.com", "google.com"), domain


@every_fixture
def test_ranges_run_forwards(path):
    pairs = [
        ("start_time", "end_time"),
        ("starts_at", "ends_at"),
        ("current_period_start", "current_period_end"),
        ("startsAt", "endsAt"),
        ("start", "end"),
        ("created_at", "updated_at"),
    ]
    for start, end in pairs:
        for node in find(FIXTURES[path]["response"], start):
            a, b = node[start], node.get(end)
            if isinstance(a, dict) and isinstance(b, dict):
                a, b = (x.get("dateTime") or x.get("date") for x in (a, b))
            if b is not None:
                assert a <= b, (start, a, b)


def test_paddle_amounts_add_up():
    checked = 0
    for item in FIXTURES.values():
        if ACTIONS[item["action"]].app != "paddle":
            continue
        for node in find(item["response"], "subtotal"):
            assert Decimal(node["subtotal"]) + Decimal(node["tax"]) == Decimal(node["total"])
            checked += 1
    assert checked > 5


def test_stripe_invoice_amounts_add_up():
    for item in FIXTURES.values():
        for node in find(item["response"], "amount_remaining"):
            assert node["amount_paid"] + node["amount_remaining"] == node["amount_due"]
            assert sum(line["amount"] for line in node["lines"]["data"]) == node["total"]


# The checks above mean little unless the validator can fail.


@pytest.fixture
def free_busy():
    path = "google_calendar/GOOGLE_CALENDAR_QUERY_FREE_BUSY/1.json"
    schema = load_schema("google_calendar", "GOOGLE_CALENDAR_QUERY_FREE_BUSY")
    return copy.deepcopy(FIXTURES[path]["response"]), schema


def test_validator_rejects_an_undocumented_key(free_busy):
    payload, schema = free_busy
    # Google doesn't return free times, though some integrations add them.
    next(iter(payload["calendars"].values()))["free"] = []
    assert any("undocumented key" in p for p in problems(payload, schema))


def test_validator_rejects_a_wrong_type(free_busy):
    payload, schema = free_busy
    payload["timeMin"] = 1797670800
    assert problems(payload, schema)


@pytest.mark.parametrize("value", ["tomorrow", "2026-12-19T09:00:00", "2026-13-19T09:00:00Z"])
def test_validator_rejects_a_bad_datetime(free_busy, value):
    payload, schema = free_busy
    payload["timeMin"] = value
    assert problems(payload, schema)


def test_validator_rejects_a_missing_key():
    path = "calendly/CALENDLY_LIST_AVAILABLE_TIMES/1.json"
    payload = copy.deepcopy(FIXTURES[path]["response"])
    del payload["collection"][0]["status"]
    assert problems(payload, load_schema("calendly", "CALENDLY_LIST_AVAILABLE_TIMES"))


def test_validator_rejects_a_value_outside_the_enum():
    payload = copy.deepcopy(FIXTURES["zendesk/ZENDESK_GET_TICKET/1.json"]["response"])
    payload["ticket"]["status"] = "waiting"
    assert problems(payload, load_schema("zendesk", "ZENDESK_GET_TICKET"))


def test_validator_accepts_an_empty_result():
    empty = {"status": "success", "data": {}}
    assert problems(empty, load_schema("calcom", "CALCOM_LIST_SLOTS")) == []
