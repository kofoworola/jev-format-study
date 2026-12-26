"""Reproducible random numbers.

Each random choice gets its own generator, derived from the master seed and a
name for the choice. Adding a fixture or changing the order of work therefore
leaves every other choice as it was.
"""

import hashlib
import json
import random


def derive_seed(master_seed: int, *parts: str | int) -> int:
    """A 64-bit seed that is the same on every machine and in every process."""
    key = json.dumps([master_seed, *parts], separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")


def rng(master_seed: int, *parts: str | int) -> random.Random:
    """A generator for one choice, such as rng(seed, "payload", fixture_id, 3)."""
    return random.Random(derive_seed(master_seed, *parts))
