"""Kill a writer after SQL mutations and before COMMIT. No sleep-based race."""

import json
import os
import selectors
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from liveindex import Index, Source


def child(path, action):
    class Interrupted(Index):
        @contextmanager
        def _connection(self, *args, **kwargs):
            with super()._connection(*args, **kwargs) as db:
                db.execute("PRAGMA cache_size=4")
                db.execute("PRAGMA cache_spill=ON")
                yield db

        def _before_publish(self, db, operation):
            import signal

            assert operation == action
            assert db.in_transaction
            # Force dirty pages to spill even in the small rebuild case. These
            # extra rows must disappear along with the real unpublished change.
            db.execute("CREATE TABLE interrupted_scratch (payload BLOB)")
            db.executemany("INSERT INTO interrupted_scratch VALUES(zeroblob(8192))", [()] * 64)
            wal_bytes = Path(str(path) + "-wal").stat().st_size
            assert wal_bytes > 32
            print(json.dumps({"phase": "uncommitted", "wal_bytes": wal_bytes}), flush=True)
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
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                assert selector.select(120), "writer failed to reach the pre-commit boundary"
            state = json.loads(proc.stdout.readline())
            assert state["phase"] == "uncommitted" and state["wal_bytes"] > 32
            reader = Index(path)
            assert reader.search("durable").hits[0].text == "durable"
            assert not reader.search("revived", mode="literal").hits
        finally:
            proc.kill()
            proc.wait(timeout=10)
        recovered = Index(path)
        assert recovered.check(deep=True) == 2
        assert recovered.status()["generation"] == 0
        with recovered._snapshot() as (connection, _):
            assert (
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE name='interrupted_scratch'"
                ).fetchone()
                is None
            )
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
                    "uncommitted_wal_bytes": state["wal_bytes"],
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
