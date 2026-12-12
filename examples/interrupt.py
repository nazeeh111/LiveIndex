"""Kill a writer after SQL mutations and before COMMIT. No sleep-based race."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from liveindex import Index, Source


def child(path, action):
    class Interrupted(Index):
        def _before_publish(self, db, operation):
            import signal

            assert operation == action
            assert db.in_transaction
            print("uncommitted", flush=True)
            signal.pause()

    writer = Interrupted(path)
    if action == "rebuild":
        writer.rebuild()
    else:
        writer.apply([Source.text("removed", "revived"), Source.text("kept", "dirty")])


def run(path):
    db = Index(path)
    db.apply([Source.text("removed", "obsolete"), Source.text("kept", "durable")])
    assert db.delete("removed") == 2
    for action in ("update", "rebuild"):
        proc = subprocess.Popen(
            [sys.executable, __file__, str(path), action], text=True, stdout=subprocess.PIPE
        )
        try:
            assert proc.stdout.readline().strip() == "uncommitted"
            reader = Index(path)
            assert reader.search("durable").hits[0].text == "durable"
            assert not reader.search("revived", mode="literal").hits
        finally:
            proc.kill()
            proc.wait(timeout=10)
        recovered = Index(path)
        assert recovered.check(deep=True) == 2
        assert recovered.status()["generation"] == 0
        for mode in ("semantic", "exact", "hybrid", "literal", "lexical"):
            for term in ("obsolete", "revived", "dirty", "durable"):
                result = recovered.search(term, mode=mode)
                assert result.revision == 2
                assert all(h.key == "kept" and h.text == "durable" for h in result.hits)
        assert recovered.search("durable", mode="literal").hits[0].key == "kept"
        print(
            json.dumps(
                {
                    "interrupted": action,
                    "exit": proc.returncode,
                    "revision": 2,
                    "removed_absent": True,
                    "original_visible": True,
                }
            )
        )
    assert recovered.put("new", "writable again") == 3
    assert recovered.check(deep=True) == 3


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    if len(sys.argv) == 3:
        child(*sys.argv[1:])
    else:
        with tempfile.NamedTemporaryFile(dir=os.environ.get("TMPDIR"), suffix=".db") as file:
            run(Path(file.name))
