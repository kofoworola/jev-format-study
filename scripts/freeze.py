"""Freezes the dataset: writes the SHA-256 of both splits to data/FROZEN.json.
Refuses to replace an existing freeze."""

import json

from jevfmt.config import DATA_DIR
from jevfmt.dataset import FROZEN, sha256


def main() -> None:
    if FROZEN.exists():
        raise SystemExit("The dataset is already frozen.")
    out = {}
    for split in ("development", "test"):
        path = DATA_DIR / f"{split}.jsonl"
        out[f"{split}_sha256"] = sha256(path)
        out[f"{split}_cases"] = sum(1 for _ in path.open())
    FROZEN.write_text(json.dumps(out, indent=2) + "\n")
    print(FROZEN.read_text())


if __name__ == "__main__":
    main()
