"""Exercise the native macOS services, independently of the saved demo and OCR fallback."""

from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from liveindex import Index, Source
from liveindex.apple import Apple, recognize
from liveindex.demo import ROOT
from liveindex.encoders import normalized


def probe():
    if platform.system() != "Darwin":
        raise RuntimeError("macOS is required")
    scan = (ROOT / "North pier fieldbook.pdf").read_bytes()
    ocr = recognize(scan, pdf=True)
    found = [
        {"page": part["page"], "text": part["text"], "box": part.get("box")}
        for part in ocr["fragments"]
        if "clock drift" in part["text"].lower() and part.get("box")
    ]
    report = {
        "commit": os.getenv("GITHUB_SHA"),
        "platform": platform.mac_ver()[0],
        "arch": platform.machine(),
        "sha256": hashlib.sha256(scan).hexdigest(),
        "vision_hits": found,
        "vision_issues": ocr["issues"],
        "vision_page_2": any(p["page"] == 2 for p in found),
        "encoder": None,
    }
    try:
        model = Apple()
    except RuntimeError as error:
        report["encoder_issue"] = str(error)
        return report
    report["encoder"] = model.fingerprint
    docs = [
        Source.text("sea", "A boat sailed over the ocean."),
        Source.text("hill", "Snow covers the mountain."),
        Source.text("city", "Buses and cars cross the busy road."),
    ]
    with TemporaryDirectory() as tmp:
        db = Index(Path(tmp) / "field.db", encoder=model)
        assert db.apply(docs) == 1
        query = "A ship on the sea"
        hit = db.search(query, mode="exact", k=1).hits[0]
        values = normalized(model, [query] + [s.parts[0].text for s in docs])
        assert hit.key == docs[int(np.argmax(values[1:] @ values[0]))].key
        report["winner"] = hit.key
        assert db.delete(hit.key) == 2
        assert all(h.key != hit.key for h in db.search(query, mode="semantic").hits)
        assert db.check(deep=True) == 2
        report["deleted_absent"] = True
    return report


if __name__ == "__main__":
    result = probe()
    print(json.dumps(result))
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/apple.json").write_text(json.dumps(result, indent=2) + "\n")
