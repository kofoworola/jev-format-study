"""The formats that the study compares."""

from importlib import import_module

from jevfmt.formats.rules import Rules


def rules_for(app: str) -> Rules:
    return import_module(f"jevfmt.formats.{app}").RULES
