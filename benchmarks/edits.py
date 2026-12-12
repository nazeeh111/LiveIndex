"""Development probe. Change one declaration in the real CPython event loop module."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from liveindex import Index

from .profile import environment
from .streams import checkout, sha


def run():
    name = "Lib/asyncio/base_events.py"
    text = next(body for filename, body in checkout() if filename == name)
    report = {"environment": environment(), "path": name, "body": sha(text), "rows": []}
    work = Path(".work/replays")
    work.mkdir(parents=True, exist_ok=True)
    for reuse in (False, True):
        with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as tmp:
            db = Index(Path(tmp) / "index.db", reuse_unchanged=reuse)
            db.put(name, text)
            for n in range(5):
                changed = text.replace("class BaseEventLoop(", f"class BaseEventLoop{n}(", 1)
                assert text != changed
                before = db.status()
                cpu = time.process_time()
                begin = time.perf_counter()
                db.put(name, changed)
                elapsed = time.perf_counter() - begin
                spent = time.process_time() - cpu
                after = db.status()
                assert db.search(f"BaseEventLoop{n}", mode="literal").hits[0].key == name
                assert not db.search(f"BaseEventLoop{n - 1}", mode="literal").hits
                assert db.check(deep=True) == n + 2
                report["rows"].append(
                    {
                        "reuse": reuse,
                        "step": n,
                        "cpu_s": spent,
                        "elapsed_s": elapsed,
                        "encoded": after["encoded"]["write"] - before["encoded"]["write"],
                        "reused": after["reused"] - before["reused"],
                        "chunks": after["chunks"],
                    }
                )
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
