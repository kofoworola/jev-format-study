# ruff: noqa: E501
import json
from datetime import datetime

import pytest

from jevfmt.config import load_actions, load_study
from jevfmt.formats import rules_for
from jevfmt.formats.engine import FORMATS, FULL, RAW, WRAPPERS, by_name, name, render, wrap
from jevfmt.payloads import generate
from jevfmt.seeds import rng

STUDY = load_study()
NOW = datetime(2026, 12, 19, 9, 0, tzinfo=STUDY.tz)
PERIOD = {"timeMin": "2026-12-19T09:00:00Z", "timeMax": "2026-12-21T04:00:00Z"}
BUSY = PERIOD | {
    "calendars": {"x": {"busy": [{"start": "2026-12-19T17:00:00Z", "end": "2026-12-20T09:30:00Z"}]}}
}


def show(fmt: str, response=BUSY, action="GOOGLE_CALENDAR_QUERY_FREE_BUSY", app="google_calendar"):
    return render(action, {}, response, "none", NOW, rules_for(app), by_name(fmt))


def test_there_are_64_formats_with_unique_names():
    assert len(FORMATS) == len({name(f) for f in FORMATS}) == 64
    assert all(by_name(name(f)) == f for f in FORMATS)


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_raw_is_the_untouched_json(wrapper):
    text = render("A", {"q": 1}, BUSY, wrapper, NOW, rules_for("google_calendar"), RAW)
    head, body = text.split("\n", 1)
    assert head == 'A {"q": 1} returned:'
    assert json.loads(body) == wrap(BUSY, wrapper, False)


def test_readable():
    assert "Saturday 19 December 2026, 17:00" in show("readable")
    invoice = {
        "object": "list",
        "url": "/",
        "has_more": False,
        "data": [
            {
                "id": "re_1",
                "amount": 4900,
                "currency": "gbp",
                "status": "pending",
                "created": 1797670800,
            }
        ],
    }
    text = show("readable", invoice, "STRIPE_LIST_REFUNDS", "stripe")
    assert "£49.00" in text and "4900" not in text and "Saturday 19 December 2026" in text


def test_parts_of_readable():
    assert "2026-12-19T17:00:00Z (Saturday)" in show("weekday")
    assert "2026-12-19T17:00:00+00:00" in show("local")
    refund = {
        "data": [{"amount": 4900, "currency": "gbp", "created": 1797670800}],
        "has_more": False,
    }
    text = show("money", refund, "STRIPE_LIST_REFUNDS", "stripe")
    assert "£49.00" in text and "1797670800" in text


def test_split_cuts_at_midnight():
    text = show("lines+readable+split")
    assert "Saturday 19 December 2026, 17:00 to 24:00" in text
    assert "Sunday 20 December 2026, 00:00 to 09:30" in text


def test_implied_states_the_free_times():
    text = show("lines+readable+implied")
    assert "free: Saturday 19 December 2026, 09:00 to 17:00" in text
    assert "free: Sunday 20 December 2026, 09:30 to Monday 21 December 2026, 04:00" in text


def test_times_lists_quarter_hours():
    short = PERIOD | {
        "calendars": {
            "x": {"busy": [{"start": "2026-12-19T17:00:00Z", "end": "2026-12-19T17:45:00Z"}]}
        }
    }
    assert "(times: 17:00, 17:15, 17:30)" in show("lines+readable+times", short)


def test_clean_drops_the_wrapper_and_noise():
    text = render(
        "A", {}, BUSY | {"kind": "k"}, "mcp", NOW, rules_for("google_calendar"), by_name("clean")
    )
    assert "isError" not in text and "kind" not in text and "2026-12-19T17:00:00Z" in text


def test_summer_time_is_london_time():
    r = {"start": {"dateTime": "2027-06-16T09:00:00Z"}, "end": {"dateTime": "2027-06-16T10:00:00Z"}}
    assert "Wednesday 16 June 2027, 10:00" in show("readable", r, "GOOGLE_CALENDAR_GET_EVENT")


@pytest.mark.parametrize("action", load_actions().actions, ids=lambda a: a.action)
def test_every_format_renders_every_action(action):
    rules = rules_for(action.app)
    for edge in ("none", "error"):
        for i in range(6):
            made = generate(STUDY, action.app, action.action, rng(1, action.action, i), edge)
            p = made.payload
            assert rules.is_error(p.response) == (edge == "error")
            for fmt in FORMATS:
                for wrapper in WRAPPERS:
                    text = render(action.action, p.args, p.response, wrapper, made.now, rules, fmt)
                    assert text.startswith(action.action)
    assert FULL
