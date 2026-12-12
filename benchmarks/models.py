"""Explicit model staging outside measured runs."""

import json
from pathlib import Path

from liveindex.minilm import provision

DIRECTORY = Path(".work/model")

if __name__ == "__main__":
    Path("evidence/models.json").write_text(
        json.dumps(provision(DIRECTORY, download=True), indent=2) + "\n"
    )
