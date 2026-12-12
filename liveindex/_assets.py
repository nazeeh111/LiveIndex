"""Checksum and provision explicitly selected public model files."""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def model_files(directory, repo, revision, files, *, download=False):
    directory = Path(directory)
    manifest = {"repo": repo, "revision": revision, "files": {}}
    for name, expected in files.items():
        target = directory / Path(name).name
        if not target.is_file() and download:
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
                temp = Path(output.name)
            try:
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
                        "240",
                        "--proto",
                        "=https",
                        f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
                        "-o",
                        str(temp),
                    ],
                    check=True,
                )
                if _digest(temp) != expected:
                    raise ValueError(f"Model checksum failed for {name}")
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        if not target.is_file() or _digest(target) != expected:
            raise ValueError(
                f"Missing or mismatched {name}. Provision a fresh directory for {repo}"
            )
        manifest["files"][name] = {"sha256": expected, "bytes": target.stat().st_size}
    return manifest
