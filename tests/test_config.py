from datetime import datetime, time, timedelta

import pytest
import yaml
from pydantic import ValidationError

from jevfmt.config import STUDY_FILE, Actions, Study, load_actions, load_study


@pytest.fixture
def raw():
    return yaml.safe_load(STUDY_FILE.read_text())


def test_committed_config_is_valid():
    load_study()
    load_actions()


def test_reference_dates_cover_winter_and_summer_time():
    study = load_study()
    offsets = {datetime.combine(d, time(12), study.tz).utcoffset() for d in study.reference_dates}
    assert offsets == {timedelta(0), timedelta(hours=1)}


@pytest.mark.parametrize("model", ["typesafe/jev-1.16", "~typesafe/jev-latest"])
def test_undated_model_is_rejected(raw, model):
    raw["decision"]["primary_model"] = model
    with pytest.raises(ValidationError, match="primary_model"):
        Study.model_validate(raw)


def test_judge_must_differ_from_drafter(raw):
    raw["llm"]["judge_model"] = raw["llm"]["draft_model"]
    with pytest.raises(ValidationError, match="must differ"):
        Study.model_validate(raw)


def test_misspelled_setting_is_rejected(raw):
    raw["runner"]["budget"] = 1
    with pytest.raises(ValidationError, match="budget"):
        Study.model_validate(raw)


def test_unknown_timezone_is_rejected(raw):
    raw["timezone"] = "Europe/Nowhere"
    with pytest.raises(ValidationError, match="unknown timezone"):
        Study.model_validate(raw)


def action(name, **extra):
    return {"action": name, "app": "x", "spec": "x", "operation": "get /x"} | extra


def test_app_cannot_be_partly_held_out():
    with pytest.raises(ValidationError, match="partly held out"):
        Actions.model_validate(
            {
                "actions": [
                    action("X_ONE", held_out=True),
                    action("X_TWO"),
                ]
            }
        )


def test_duplicate_action_is_rejected():
    with pytest.raises(ValidationError, match="listed twice"):
        Actions.model_validate({"actions": [action("X_ONE")] * 2})
