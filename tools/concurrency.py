"""Drive independent reader, writer and maintenance processes against one local index.

The readers begin on a warm snapshot before a deletion. They pause with the SQLite
transaction still open, then finish after the competing commit. Every subsequent
query checks the full expected live set and the exact source edition. This program
creates its own temporary collection and never opens a user database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from liveindex import Conflict, Index, Source

COUNT = 48
MODES = ("literal", "identifier", "semantic", "hybrid", "lexical", "exact")


def edition(revision):
    start = revision % 3
    return {
        str(i): f"def source_{i}():\n    return locator_{revision} + shared_marker\n"
        for i in range(COUNT)
        if i % 3 != start
    }


def commit(index, revision):
    before = edition(revision - 1) if revision > 1 else {}
    after = edition(revision)
    assert (
        index.apply(
            [Source.text(key, body) for key, body in after.items()],
            delete=before.keys() - after.keys(),
            expected_revision=revision - 1,
        )
        == revision
    )


def wait(path, workers=()):
    deadline = time.monotonic() + 120
    while not path.exists():
        for proc in workers:
            if proc.poll() is not None:
                raise RuntimeError(
                    f"Worker exited before {path.name} with status {proc.returncode}"
                )
        if time.monotonic() > deadline:
            raise TimeoutError(f"Missing {path.name}")
        time.sleep(0.005)


def check(result, floor):
    assert result.revision >= floor and result.gaps == 0
    expected = edition(result.revision)
    assert len(result.hits) == len(expected)
    assert set(expected) == {hit.key for hit in result.hits}
    for hit in result.hits:
        text = expected[hit.key]
        assert hit.text == text and hit.source_revision == result.revision
        assert hit.digest == hashlib.sha256(text.encode()).hexdigest()
        assert hit.line == 2 and hit.column == text.splitlines()[1].index("shared_marker") + 1
        assert hit.text[hit.start : hit.end] == "shared_marker"


def reader(root, name, rounds):
    class Paused(Index):
        pause = False

        @contextmanager
        def _snapshot(self):
            with super()._snapshot() as pair:
                if self.pause:
                    self.pause = False
                    (root / f"ready-{name}").touch()
                    wait(root / "committed")
                yield pair

    index = Paused(root / "live.db")
    check(index.search("shared_marker", k=COUNT, mode="semantic"), 1)
    index.pause = True
    earlier = index.search("shared_marker", k=COUNT, mode="semantic")
    assert earlier.revision == 1
    check(earlier, 1)
    checked = 2
    revisions = set()
    # Even if a very fast writer finishes, exercise every lookup path on the final state.
    while not (root / "done").exists():
        floor = max(2, index.revision)
        mode = MODES[checked % len(MODES)]
        current = index.search("shared_marker", k=COUNT, mode=mode)
        check(current, floor)
        revisions.add(current.revision)
        checked += 1
    for mode in MODES:
        check(index.search("shared_marker", k=COUNT, mode=mode), rounds)
        checked += 1
    assert index.revision == rounds
    return {
        "queries": checked,
        "observed_revisions": sorted(revisions),
        "pinned_before_delete": True,
    }


def maintain(root):
    class Superseded(Index):
        pause = True

        def _encode(self, texts, cause):
            if self.pause and cause == "maintenance":
                self.pause = False
                (root / "ready-maintain").touch()
                wait(root / "committed")
            return super()._encode(texts, cause)

    index = Superseded(root / "live.db")
    try:
        index.rebuild()
    except Conflict:
        pass
    else:
        raise AssertionError("Superseded maintenance was published")
    conflicts, published, compacted, busy = 1, 0, 0, 0
    while not (root / "done").exists():
        try:
            index.rebuild()
            published += 1
        except Conflict:
            conflicts += 1
        if (published + conflicts) % 4 == 0:
            report = index.compact()
            compacted += 1
            busy += int(report["busy"])
    return {
        "rebuild_conflicts": conflicts,
        "published_rebuilds": published,
        "compactions": compacted,
        "busy": busy,
    }


def experiment(root, rounds):
    index = Index(root / "live.db")
    commit(index, 1)
    processes = {}
    try:
        for name in ["reader-a", "reader-b", "reader-c", "maintain"]:
            processes[name] = subprocess.Popen(
                [
                    sys.executable,
                    __file__,
                    "--worker",
                    name,
                    "--root",
                    str(root),
                    "--rounds",
                    str(rounds),
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
        for name in processes:
            wait(root / f"ready-{name}", processes.values())
        commit(index, 2)
        (root / "committed").touch()
        for revision in range(3, rounds + 1):
            commit(index, revision)
        (root / "done").touch()
        output = {}
        for name, proc in processes.items():
            data, _ = proc.communicate(timeout=120)
            assert proc.returncode == 0, (name, proc.returncode)
            output[name] = json.loads(data)
    finally:
        for proc in processes.values():
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
    before = index.status()
    assert index.rebuild() == rounds
    assert not index.compact()["busy"]
    fresh = Index(index.path)
    assert fresh.check(deep=True) == rounds
    check(fresh.search("shared_marker", mode="semantic", k=COUNT), rounds)
    after = fresh.status()
    assert after["generation"] == output["maintain"]["published_rebuilds"] + 1
    return {
        "commit": os.getenv("GITHUB_SHA"),
        "sqlite": sqlite3.sqlite_version,
        "revisions": rounds,
        "live_sources": after["sources"],
        "before_final_maintenance": before["storage"],
        "after_final_maintenance": after["storage"],
        "final_generation": after["generation"],
        "workers": output,
        "deep_check": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=120)
    parser.add_argument("--worker")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.rounds < 3:
        parser.error("Use at least three revisions")
    if args.worker:
        result = (
            maintain(args.root)
            if args.worker == "maintain"
            else reader(args.root, args.worker, args.rounds)
        )
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            result = experiment(Path(temp), args.rounds)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
