import argparse

import pytest

from jevfmt.cli import add_run_options, select
from jevfmt.config import load_study
from jevfmt.secrets import api_key
from jevfmt.seeds import derive_seed, rng


def test_seed_is_stable_across_processes_and_versions():
    # A fixed value: if it changes, the published dataset can't be rebuilt.
    assert derive_seed(1, "payload", "a", 0) == 1529227559491397398


def test_seed_parts_are_not_joined_ambiguously():
    seeds = {
        derive_seed(1, "ab", "c"),
        derive_seed(1, "a", "bc"),
        derive_seed(1, "abc"),
        derive_seed(1, "a", 1),
        derive_seed(1, "a", "1"),
        derive_seed(2, "a", 1),
    }
    assert len(seeds) == 6


def test_rng_repeats():
    assert rng(1, "x").random() == rng(1, "x").random()


def parse(*argv):
    parser = argparse.ArgumentParser()
    add_run_options(parser)
    return parser.parse_args(argv)


@pytest.mark.parametrize(
    ("argv", "count"),
    [
        ([], 5),
        (["--limit", "2"], 2),
        (["--limit", "50"], 5),
        (["--live"], 100),
        (["--live", "--limit", "50"], 50),
    ],
)
def test_dry_run_is_the_default_and_is_capped(argv, count):
    assert len(select(range(100), parse(*argv), load_study().runner)) == count


def test_api_key_is_never_shown(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("TEST_API_KEY=not-a-real-value\n")
    key = api_key("TEST_API_KEY", env)
    assert key.get_secret_value() == "not-a-real-value"
    assert "not-a-real-value" not in f"{key} {key!r}"


def test_missing_key_is_named(tmp_path, monkeypatch):
    monkeypatch.delenv("TEST_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TEST_API_KEY"):
        api_key("TEST_API_KEY", tmp_path / ".env")
