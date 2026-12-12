"""The demo uses real OCR output bound to the included PDF, even on a minimal install."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

from .ingest import extract
from .models import Part, Source

DATA = Path(__file__).with_name("demo_data")
ROOT = Path(__file__).with_name("sample").resolve()


def scan(index):
    sources = []
    for path in sorted(ROOT.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        raw = path.read_bytes()
        if path.suffix != ".pdf":
            sources.append(extract(path, raw, str(ROOT)))
            continue
        data = json.loads((DATA / "scan.json").read_text())
        digest = sha256(raw).hexdigest()
        if digest != data["sha256"]:
            raise ValueError("The sample PDF changed. Regenerate its OCR cache")
        parts = tuple(
            Part(
                v["text"], v["line"], v["column"], v["page"], tuple(v["box"]) if v["box"] else None
            )
            for v in data["parts"]
        )
        sources.append(Source(str(path), parts, digest, len(raw), "pdf", root=str(ROOT)))
    return index.apply(sources)
