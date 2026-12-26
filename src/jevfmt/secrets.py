"""Reads API keys from .env, or from the environment, without exposing them."""

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

from jevfmt.config import ROOT


def api_key(name: str, env_file: Path = ROOT / ".env") -> SecretStr:
    """The key called name. It prints as asterisks; call get_secret_value()
    only where the request header is built."""
    value = os.environ.get(name) or dotenv_values(env_file).get(name)
    if not value:
        raise RuntimeError(f"{name} is not set in the environment or in .env")
    return SecretStr(value)
