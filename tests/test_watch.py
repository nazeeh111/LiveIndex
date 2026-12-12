"""Keep a library reader open while the real watch command reconciles files."""

import json
import os
import selectors
import subprocess
import sys
import time

import pytest

from liveindex import Conflict, Index
from liveindex.ingest import verified_bytes


def event(process, accept):
    deadline = time.monotonic() + 60
    last = None
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while (remaining := deadline - time.monotonic()) > 0 and selector.select(remaining):
            line = process.stdout.readline()
            assert line, "watch exited before reporting the change"
            last = json.loads(line)
            if "revision" in last and accept(last):
                return last
    pytest.fail(f"watch never reported the expected commit. Last event {last}")


def test_watch_repair_same_stat_edit_and_delete(tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    code = folder / "code with spaces.py"
    code.write_text("def first_symbol(): pass\n")
    initial = code.stat()
    broken = folder / "notes.md"
    broken.write_bytes(b"\x00bad")
    index = Index(tmp_path / "index.db")
    command = [
        sys.executable,
        "-m",
        "liveindex",
        "--db",
        str(index.path),
        "watch",
        str(folder),
        "--interval",
        "0.25",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=0) as watcher:
        try:
            start = event(watcher, lambda row: row["processed"] == 2)
            assert [g["key"] for g in start["gaps"]] == [str(broken.resolve())]
            first = index.search("first_symbol", mode="identifier")
            assert first.revision == start["revision"] and first.gaps == 1
            assert first.hits[0].column == 5
            assert index.search("first_symbol", mode="semantic").hits[0].key == str(code.resolve())

            replacement = tmp_path / "pending"
            replacement.write_text("def final_symbol(): pass\n")
            os.utime(replacement, ns=(initial.st_atime_ns, initial.st_mtime_ns))
            replacement.replace(code)
            assert code.stat().st_size == initial.st_size
            assert code.stat().st_mtime_ns == initial.st_mtime_ns
            changed = event(watcher, lambda row: row["revision"] > first.revision)
            assert len(changed["gaps"]) == 1
            assert index.search("final_symbol", mode="identifier").hits[0].column == 5
            replacement.write_text("File now readable.")
            replacement.replace(broken)
            fixed = event(
                watcher, lambda row: not row["gaps"] and row["revision"] > changed["revision"]
            )
            assert not index.search("first_symbol", mode="literal").hits
            with pytest.raises(Conflict):
                verified_bytes(index, first.hits[0].chunk, first.revision)
            second = index.search("final_symbol", mode="identifier")
            assert second.revision == fixed["revision"] and second.gaps == 0
            assert (
                verified_bytes(index, second.hits[0].chunk, second.revision)[2] == code.read_bytes()
            )
            assert index.search("readable", mode="lexical").hits[0].key == str(broken.resolve())

            code.unlink()
            deleted = event(watcher, lambda row: row["deleted"] == 1)
            assert deleted["revision"] > fixed["revision"]
            for mode in ("hybrid", "semantic", "exact", "identifier", "literal", "lexical"):
                answer = index.search("final_symbol", mode=mode)
                assert answer.revision == deleted["revision"]
                assert all(hit.key == str(broken.resolve()) for hit in answer.hits)
            assert index.check(deep=True) == deleted["revision"]
        finally:
            watcher.terminate()
            watcher.wait(timeout=10)
