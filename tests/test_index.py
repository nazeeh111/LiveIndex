import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import numpy as np
import pytest

from liveindex import Conflict, Index, Portable, Source, split
from liveindex.ingest import sync, verified_bytes


@pytest.mark.parametrize("bits", [4, 8])
def test_revision_and_removal(tmp_path, bits):
    index = Index(tmp_path / "index", bits=bits, cache_bytes=1536 * 4)
    rows = [Source.text(str(i), f"Class_{i} and verify_digest_{i}") for i in range(257)]
    assert index.apply(rows) == 1
    assert index.apply(rows) == 1
    assert index.search("verify_digest_52").hits[0].key == "52"
    assert index.apply([Source.text("52", "different")], delete=["2", "70", "256"]) == 2
    assert index.delete("2") == 2
    assert not index.search("verify_digest_52", mode="literal").hits
    for mode in ("exact", "hybrid", "lexical", "semantic"):
        results = index.search("verify_digest_52", mode=mode, k=500)
        assert results.revision == 2
        assert all(hit.key not in {"2", "70", "256"} for hit in results.hits)
        assert all(hit.key != "52" or hit.text == "different" for hit in results.hits)
    assert index.check(deep=True) == 2
    assert index.rebuild() == 2
    assert index.status()["chunks"] == 254
    assert not index.compact()["busy"]
    assert index.check(deep=True) == 2
    assert Index(index.path).codec.bits == bits
    with pytest.raises(Conflict):
        index.delete("52", expected_revision=1)


def test_pinned_reader_and_late_cache_entry(tmp_path):
    ready, resume = Event(), Event()

    class Blocking(Portable):
        def encode(self, texts):
            if texts == ["reader"]:
                ready.set()
                assert resume.wait(10)
            return super().encode(texts)

    index = Index(tmp_path / "i", encoder=Blocking())
    index.put("a", "before")
    with ThreadPoolExecutor(1) as pool:
        query = pool.submit(index.search, "reader")
        assert ready.wait(10)
        try:
            assert index.delete("a") == 2
            assert not Index(index.path).search("before").hits
        finally:
            resume.set()
        snapshot = query.result(10)
    assert snapshot.revision == 1
    assert [hit.text for hit in snapshot.hits] == ["before"]
    assert index.status()["cache"]["entries"] == 0
    assert not index.search("after").hits


def test_rebuild_superseded(tmp_path, monkeypatch):
    index = Index(tmp_path / "i")
    index.put("a", "before")
    writer = Index(index.path)
    old = index._encode

    def encode(texts, cause):
        if cause == "maintenance":
            writer.put("a", "after")
        return old(texts, cause)

    monkeypatch.setattr(index, "_encode", encode)
    with pytest.raises(Conflict):
        index.rebuild()
    assert index.status()["generation"] == 0
    assert index.search("after").hits[0].text == "after"
    assert index.check(deep=True) == 2


def test_rollback_and_wrong_model(tmp_path, monkeypatch):
    index = Index(tmp_path / "i")
    index.put("a", "before")

    def fail(db, operation):
        raise OSError("out of space")

    monkeypatch.setattr(index, "_before_publish", fail)
    with pytest.raises(OSError):
        index.rebuild()
    with pytest.raises(OSError):
        index.put("a", "after")
    assert index.check(deep=True) == 1
    assert index.search("before").hits[0].text == "before"
    other = Portable()
    other.fingerprint = "changed"
    with pytest.raises(ValueError, match="Encoder mismatch"):
        Index(index.path, encoder=other)


def test_exact_navigation_and_gaps(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    code = root / "server.py"
    code.write_text("# code\n  open_file_2()\n")
    (root / "bad.txt").write_bytes(b"\xff")
    (root / "link.txt").symlink_to(code)
    index = Index(tmp_path / "i")
    assert sync(index, root)["skipped"] == 1
    res = index.search("open_file_2")
    assert res.gaps == 1
    hit = res.hits[0]
    assert (hit.line, hit.column) == (2, 3)
    assert verified_bytes(index, hit.chunk, res.revision)[2] == code.read_bytes()
    assert sync(index, root)["revision"] == res.revision
    code.write_text("changed")
    with pytest.raises(Conflict):
        verified_bytes(index, hit.chunk, res.revision)
    code.unlink()
    (root / "bad.txt").write_text("repaired")
    assert sync(index, root)["deleted"] == 1
    assert not index.search("open_file_2", mode="literal").hits
    assert index.search("repaired").gaps == 0


def test_ownership(tmp_path):
    path = tmp_path / "sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE mine (value)")
    db.close()
    original = path.read_bytes()
    with pytest.raises(ValueError):
        Index(path)
    assert original == path.read_bytes()


@pytest.mark.parametrize("policy", ["adaptive", "lru", "retain", "recompute"])
def test_cache_bound_and_reference(tmp_path, policy):
    index = Index(tmp_path / "i", bits=4, cache_bytes=1536 * 2, policy=policy)
    texts = ["car", "physician", "ship", "railway", "vehicle", "fast automobile"]
    index.apply([Source.text(str(i), s) for i, s in enumerate(texts)])
    for query in ("car", "train", "car", "vessel"):
        exact = index.search(query, mode="exact", k=3)
        approx = index.search(query, mode="semantic", k=3, refine=6)
        assert [h.key for h in exact.hits] == [h.key for h in approx.hits]
        assert index.status()["cache"]["payload_bytes"] <= 3072
    assert index.search("doctor", mode="semantic", k=1).hits[0].text == "physician"


def test_long_lines_and_malformed_vectors(tmp_path):
    pieces = split("a" * 37 + "\nhello\n", limit=16)
    assert [(p.line, p.column) for p in pieces] == [(1, 1), (1, 17), (1, 33)]
    index = Index(tmp_path / "i")
    index.put("a", "before")
    index.encoder.encode = lambda texts: np.full((len(texts), 384), np.nan)
    with pytest.raises(ValueError):
        index.put("a", "after")
    assert index.revision == 1
