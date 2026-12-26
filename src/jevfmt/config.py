"""Loads and checks config/study.yaml and config/actions.yaml."""

from datetime import date
from pathlib import Path
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parents[2]
STUDY_FILE = ROOT / "config" / "study.yaml"
ACTIONS_FILE = ROOT / "config" / "actions.yaml"

# A model ID pinned to a dated snapshot, such as typesafe/jev-1.16-20261216.
Snapshot = Annotated[str, Field(pattern=r"^[a-z0-9-]+/[a-z0-9.-]+-20\d{6}$")]
Share = Annotated[float, Field(gt=0, lt=1)]


class Strict(BaseModel):
    """Rejects unknown keys, so that a misspelled setting fails loudly."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Decision(Strict):
    endpoint: str
    threshold: Share
    question: str
    primary_model: Snapshot
    comparison_models: tuple[Snapshot, ...]
    comparison_representations: int = Field(ge=1, le=64)


class Llm(Strict):
    endpoint: str
    draft_model: Snapshot
    judge_model: Snapshot

    @model_validator(mode="after")
    def judge_differs_from_drafter(self) -> Self:
        if self.draft_model == self.judge_model:
            raise ValueError("judge_model must differ from draft_model")
        return self


class Dataset(Strict):
    target_cases: int = Field(gt=0, multiple_of=2)  # half supported, half hallucinated
    development_share: Share
    annotation_share: Share


class Runner(Strict):
    dry_run_cases: int = Field(gt=0)
    concurrency: int = Field(gt=0)
    requests_per_second: float = Field(gt=0)
    timeout_seconds: float = Field(gt=0)
    max_attempts: int = Field(gt=0)
    budget_usd: float = Field(gt=0)


class Study(Strict):
    master_seed: int
    timezone: str
    reference_dates: tuple[date, ...] = Field(min_length=1)
    decision: Decision
    llm: Llm
    dataset: Dataset
    runner: Runner

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"unknown timezone {value!r}") from error
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class Action(Strict):
    action: str = Field(pattern=r"^[A-Z0-9_]+$")
    app: str = Field(pattern=r"^[a-z0-9_]+$")
    held_out: bool = False


class Actions(Strict):
    actions: tuple[Action, ...]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        names = [a.action for a in self.actions]
        if len(names) != len(set(names)):
            raise ValueError("an action is listed twice")
        held_out: dict[str, bool] = {}
        for a in self.actions:
            if held_out.setdefault(a.app, a.held_out) != a.held_out:
                raise ValueError(f"app {a.app!r} is only partly held out")
        return self


def load_study(path: Path = STUDY_FILE) -> Study:
    return Study.model_validate(yaml.safe_load(path.read_text()))


def load_actions(path: Path = ACTIONS_FILE) -> Actions:
    return Actions.model_validate(yaml.safe_load(path.read_text()))
