"""Check both documented demo searches with only the installed wheel and NumPy."""

import json
import sys
import tempfile
from pathlib import Path

import liveindex
from liveindex.demo import scan
from liveindex.ingest import verified_bytes


def check(root):
    if not Path(liveindex.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
        raise RuntimeError("Use the installed distribution in a fresh environment")
    index = liveindex.Index(root / "demo.db")
    assert scan(index) == 1
    assert scan(index) == 1
    assert index.status()["sources"] == 7
    assert index.check(deep=True) == 1
    for query, mode in (("Clock drift", "hybrid"), ("DRIFT_LIMIT", "identifier")):
        response = index.search(query, mode=mode)
        assert response.revision == 1 and not response.gaps
        hit = response.hits[0]
        assert hit.text[hit.start : hit.end] == query
        key, kind, data = verified_bytes(index, hit.chunk, response.revision)
        if mode == "hybrid":
            assert Path(key).name == "North pier fieldbook.pdf" and kind == "pdf"
            assert hit.page == 2 and hit.box and data.startswith(b"%PDF-")
        else:
            assert Path(key).name == "clock.py" and kind == "code"
            assert (hit.line, hit.column) == (5, 1)
            assert data.decode().splitlines()[hit.line - 1].startswith(query)
        print(json.dumps({"source": Path(key).name, "page": hit.page, "line": hit.line}))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        check(Path(directory))
