"""Provision an immutable, local-only CPU encoder for the neural replay."""

from __future__ import annotations

import json
import hashlib
import subprocess
from pathlib import Path

REPO = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DIRECTORY = Path(".work/model")


def fetch():
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    result = {"repo": REPO, "revision": REVISION, "files": {}}
    for name in ("tokenizer.json", "onnx/model.onnx"):
        target = DIRECTORY / Path(name).name
        if not target.exists():
            temp = target.with_suffix(".part")
            subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--retry",
                    "3",
                    "--max-time",
                    "180",
                    "--proto",
                    "=https",
                    f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}",
                    "-o",
                    str(temp),
                ],
                check=True,
            )
            temp.replace(target)
        result["files"][name] = {
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "bytes": target.stat().st_size,
        }
    return result


if __name__ == "__main__":
    try:
        report = fetch()
    except subprocess.CalledProcessError as problem:
        report = {"error": problem.returncode, "repo": REPO, "revision": REVISION}
    Path("evidence/models.json").write_text(json.dumps(report, indent=2) + "\n")
