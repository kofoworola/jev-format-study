"""The LLM judge baseline: the same text and the same question."""

import json
import re

SYSTEM = (
    "You check draft replies to customers. You get the customer's message, what the draft reply "
    "is written from, and the draft reply. Decide how likely this statement is to be true: "
    '"{question}" Reply with JSON only: {{"probability": <number from 0 to 1>}}'
)


def body(model: str, question: str, state: str) -> dict:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM.format(question=question)},
            {"role": "user", "content": state},
        ],
        "max_tokens": 4000,
        "reasoning": {"effort": "low"},
    }


def score(out: dict) -> float:
    text = out["choices"][0]["message"]["content"] or ""
    m = re.search(r"\{[^{}]*\}", text)
    if not m:
        raise ValueError(f"no JSON in {text[:100]!r}")
    value = float(json.loads(m.group(0))["probability"])
    if not 0 <= value <= 1:
        raise ValueError(f"{value} isn't a probability")
    return value
