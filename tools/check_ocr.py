"""Exercise fresh extraction separately from the precomputed demo."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from liveindex import Index
from liveindex.demo import ROOT
from liveindex.ingest import sync

with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    index = Index(Path(tmp) / "doc.db")
    result = sync(index, ROOT)
    assert not result["gaps"], result
    hits = index.search("Clock drift", mode="literal").hits
    hit = next(h for h in hits if h.kind == "pdf")
    assert hit.page == 2 and hit.box, hit
    assert index.check(deep=True) == 1
    info = {
        "region": hit.box,
        "page": hit.page,
        "text": hit.text,
        "document_sha256": hit.digest,
        "chunks": index.status()["chunks"],
        "sha": os.getenv("GITHUB_SHA"),
    }
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/ocr.json").write_text(json.dumps(info, indent=2) + "\n")
