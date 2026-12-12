"""Explicit, pinned provisioning for the optional Tesseract WebAssembly fallback."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from ._assets import _digest

CORE = "acffef2b66eb44a31df297e11d905f4b39001068"
LANGUAGE = "87416418657359cb625c412a48b6e1d6d41c29bd"
FILES = {
    "eng.traineddata": (
        f"tesseract-ocr/tessdata_fast/{LANGUAGE}",
        "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    ),
    "tesseract-core-lstm.wasm.js": (
        f"naptha/tesseract.js-core/{CORE}",
        "eef5f8b2f8e20e150680b20adaec4a60babafee3adbe8a94583c81fee46e8680",
    ),
}


def verify(directory):
    for name, (_, digest) in FILES.items():
        if _digest(Path(directory) / name) != digest:
            raise ValueError(f"OCR dependency checksum failed for {name}")


def provision(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, (source, digest) in FILES.items():
        target = directory / name
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
                temp = Path(f.name)
            try:
                subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "--retry",
                        "3",
                        "--max-time",
                        "180",
                        "--proto",
                        "=https",
                        f"https://raw.githubusercontent.com/{source}/{name}",
                        "-o",
                        str(temp),
                    ],
                    check=True,
                )
                if _digest(temp) != digest:
                    raise ValueError(f"Unexpected OCR asset {name}")
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
    verify(directory)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Prepare the two optional offline Tesseract assets"
    )
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    provision(args.directory)
    print(f"Verified OCR assets in {args.directory}")
