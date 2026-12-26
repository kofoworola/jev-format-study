"""Command-line options that every script shares.

A script is a dry run on a few cases unless it is given --live, so no script
can spend money or call an outside service by accident.
"""

import argparse
from collections.abc import Sequence

from jevfmt.config import Runner


def add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--live", action="store_true", help="call outside services, which can cost money"
    )
    parser.add_argument("--limit", type=int, help="process only the first LIMIT items")


def select[T](items: Sequence[T], args: argparse.Namespace, runner: Runner) -> Sequence[T]:
    """The items to process: a dry run never takes more than dry_run_cases."""
    limit = len(items) if args.limit is None else args.limit
    if limit < 0:
        raise ValueError("--limit cannot be negative")
    if not args.live:
        limit = min(limit, runner.dry_run_cases)
    return items[:limit]
