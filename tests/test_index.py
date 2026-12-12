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


def test_incomplete_reconciliation_and_overlapping_roots(tmp_path, monkeypatch):
    import os

    root = tmp_path / "root"
    child = root / "sub"
    child.mkdir(parents=True)
    removed = child / "delete.txt"
    removed.write_text("formerly present")
    index = Index(tmp_path / "index")
    sync(index, root)
    first = index.revision
    with pytest.raises(ValueError, match="Overlapping"):
        sync(index, child)
    assert index.revision == first
    removed.unlink()
    (root / "ok.txt").write_text("also present")

    def partial(path, onerror):
        onerror(PermissionError("subtree unavailable"))
        yield str(path), [], ["ok.txt"]

    with monkeypatch.context() as m:
        m.setattr(os, "walk", partial)
        assert sync(index, root)["gaps"]
    reader = Index(index.path)
    assert reader.search("present").gaps == 1
    assert reader.search("formerly", mode="literal").hits
    assert sync(index, root)["deleted"] == 1
    assert not reader.search("formerly", mode="literal").hits
    assert not reader.status()["gaps"]


def test_interrupted_batches_visible_and_repairable(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    for n in range(6):
        (root / f"file{n}.md").write_text(str(n))
    index = Index(tmp_path / "test")
    apply = index.apply

    def stop(*args, **kwargs):
        apply(*args, **kwargs)
        raise OSError("interrupted")

    with monkeypatch.context() as m:
        m.setattr(index, "apply", stop)
        with pytest.raises(OSError, match="interrupted"):
            sync(index, root, batch_size=2)
    status = Index(index.path).status()
    assert status["gaps"][0]["key"] == str(root)
    assert status["sources"] == 2
    assert not sync(index, root, batch_size=2)["gaps"]
    assert index.status()["sources"] == 6


def test_bad_notebook_and_detach(tmp_path):
    from liveindex.ingest import detach

    root = tmp_path / "root"
    root.mkdir()
    (root / "bad.ipynb").write_text('{"cells":[null]}')
    (root / "good.txt").write_text("good")
    index = Index(tmp_path / "index")
    assert "cell" in sync(index, root)["gaps"][0]["issue"]
    assert index.search("good").hits[0].text == "good"
    assert detach(index, root) == 2
    assert not index.status()["sources"]


def test_cross_part_literal_and_search_positions(tmp_path):
    index = Index(tmp_path / "index")
    index.put("text", "heading\nrésumé")
    hit = index.search("resume", mode="lexical").hits[0]
    assert hit.text[hit.start : hit.end] == "résumé"
    assert (hit.line, hit.column) == (2, 1)
    index.put("long", "x" * 1048 + "needle")
    hit = index.search("needle", mode="literal").hits[0]
    assert hit.text[hit.start : hit.end] == "needle"
    assert hit.column == 1049
    index.put("very-long", "a" * 1048 + "n" + "e" * 2500 + "dle")
    hit = index.search("n" + "e" * 2500 + "dle", mode="literal").hits[0]
    assert hit.column == 1049
    assert hit.text[hit.start : hit.end] == "n" + "e" * 2500 + "dle"


def test_replaced_index_rejects_warm_handle(tmp_path):
    index = Index(tmp_path / "a", policy="retain")
    other = Index(tmp_path / "b")
    index.put("old", "dog")
    other.put("new", "boat")
    assert index.search("dog").hits
    other.path.replace(index.path)
    with pytest.raises(Conflict, match="replaced"):
        index.search("dog")
    assert Index(index.path).search("boat").hits[0].key == "new"


def test_upgrade_preserves_v1_and_rejects_wrong_model(tmp_path):
    index = Index(tmp_path / "index")
    index.put("first", "existing")
    with index._connection() as db:
        db.executescript("DROP TABLE incomplete; DROP TABLE identity; PRAGMA user_version=1;")
    wrong = Portable()
    wrong.fingerprint = "unavailable"
    with pytest.raises(ValueError):
        Index(index.path, encoder=wrong)
    with sqlite3.connect(index.path) as db:
        assert db.execute("pragma user_version").fetchone() == (1,)
    migrated = Index(index.path)
    assert migrated.check(deep=True) == 1
    assert migrated.search("existing").hits[0].key == "first"


def test_visible_encoder_failure_and_retry(tmp_path):
    root = tmp_path / "collection"
    root.mkdir()
    file = root / "photo.txt"
    file.write_text("before")
    index = Index(tmp_path / "db")
    sync(index, root)
    file.write_text("after")
    index.encoder.encode = lambda texts: np.full((len(texts), 384), np.nan)
    with pytest.raises(ValueError):
        sync(index, root)
    reader = Index(index.path)
    result = reader.search("before")
    assert result.gaps == 1
    assert result.hits[0].text == "before"
    with pytest.raises(Conflict):
        verified_bytes(reader, result.hits[0].chunk, result.revision)
    assert not sync(reader, root)["gaps"]
    assert reader.search("after").hits[0].text == "after"


def test_version_guard_permissions_and_lock_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 45, 1))
    index = Index(tmp_path / "shared")
    assert index.path.stat().st_mode & 0o077 == 0
    index.put("a", "first")
    reader = Index(index.path, timeout=0.02)
    with index._write_gate():
        assert reader.search("first").revision == 1
        with pytest.raises(sqlite3.OperationalError, match="timeout"):
            reader.delete("a")
    assert reader.delete("a") == 2
    reader.encoder.fingerprint = "swapped weights"
    with pytest.raises(ValueError, match="identity"):
        reader.search("first")


def test_churn_frees_disk_and_keeps_active_reader(tmp_path):
    index = Index(tmp_path / "large", cache_bytes=2**20)
    index.apply([Source.text(str(i), f"passage_{i} " + ("payload " * 108)) for i in range(350)])
    original = index.path.stat().st_size
    with index._snapshot() as (reader, rev):
        assert rev == 1
        index.delete(*(str(i) for i in range(345)))
        assert index.compact()["busy"]
        assert reader.execute("SELECT count(*) FROM sources").fetchone()[0] == 350
        assert index.status()["sources"] == 5
    assert not index.compact()["busy"]
    assert index.path.stat().st_size < original // 2
    assert index.check(deep=True) == 2


@pytest.mark.parametrize("bits", [4, 8])
def test_reuse_never_moves_identity_or_stale_location(tmp_path, bits):
    from liveindex import Part

    def document(title, *lines):
        return Source(
            "places", tuple(Part(text, line=idx) for idx, text in enumerate(lines, 1)), title, 10
        )

    index = Index(tmp_path / "index", bits=bits)
    index.apply([document("a", "clock drift", "tide table", "file transfer")])
    hit = index.search("clock drift", mode="literal").hits[0]
    index.apply([document("b", "tide table", "storm warning", "clock drift", "tide table")])
    moved = index.search("clock drift", mode="literal").hits[0]
    assert (moved.line, moved.source_revision, moved.digest) == (3, 2, "b")
    assert moved.chunk != hit.chunk
    assert index.status()["reused"] == 3
    assert index.status()["encoded"]["write"] == 4
    assert not index.search("transfer", mode="literal").hits
    assert index.check(deep=True) == 2
    index.delete("places")
    index.apply([document("a", "clock drift", "tide table", "file transfer")])
    assert index.status()["reused"] == 3
    assert index.check(deep=True) == 4


def test_identifiers_respect_case_and_boundaries(tmp_path):
    index = Index(tmp_path / "db")
    index.put("math", "long_clock_id\nclock_id2\nclock_id(foo)\nClock_id")
    index.put("test", "clock id")
    (hit,) = index.search("clock_id", mode="identifier").hits
    assert (hit.key, hit.line, hit.column) == ("math", 3, 1)
    assert hit.text[hit.start : hit.end] == "clock_id"
    assert not index.search("CLOCK_id", mode="identifier").hits
    assert index.search("Clock_id", mode="identifier").hits[0].line == 4
    with pytest.raises(ValueError, match="literal"):
        index.search("++", mode="identifier")


def test_identifier_cannot_match_a_token_cut_at_page_or_chunk_edges(tmp_path):
    from liveindex import Part

    db = Index(tmp_path / "symbols")
    db.put("tail", "x" * 1050 + "alias_name")
    db.put("head", "." * 1040 + "alias_name" + "_extra")
    db.put("again", "x" * 1050 + "alias_name\nalias_name")
    pages = (Part("x" * 1050, page=1), Part("alias_name", page=2))
    db.apply([Source("pages", pages, "custom", 1060, "pdf")])
    found = db.search("alias_name", mode="identifier").hits
    assert {(h.key, h.line, h.column) for h in found} == {("again", 2, 1), ("pages", 1, 1)}


def test_spanning_identifier_and_lexical_token_anchor(tmp_path):
    db = Index(tmp_path / "db")
    db.put("intro", ";" * 1047 + "clock_id()")
    assert not db.search("clo", mode="identifier").hits
    assert not db.search("ck_id", mode="identifier").hits
    (match,) = db.search("clock_id", mode="identifier").hits
    assert (match.line, match.column, match.text[match.start : match.end]) == (1, 1048, "clock_id")
    db.put("body", "catalog\ncat")
    (term,) = db.search("cat", mode="lexical").hits
    assert (term.line, term.column) == (2, 1)
    db.put("compound", "shared_identifier\nshared_marker")
    term = next(h for h in db.search("shared_marker", mode="lexical").hits if h.key == "compound")
    assert (term.line, term.column) == (2, 1)
    assert term.text[term.start : term.end] == "shared_marker"
    long_name = "sensor" + "r" * 2350 + "_reading"
    db.put("long", "." * 1048 + long_name + " = 9")
    (match,) = db.search(long_name, mode="identifier").hits
    assert match.column == 1049 and match.text[match.start : match.end] == long_name
    db.put("long", "." * 1048 + long_name + "s")
    assert not db.search(long_name, mode="identifier").hits
    db.delete("intro")
    assert not db.search("clock_id", mode="identifier").hits


def test_migrate_v2_index_keeps_hits_and_existing_editions(tmp_path):
    db = Index(tmp_path / "before")
    db.put("source", "." * 1047 + "clock_id()")
    before = db.search("clock_id", mode="literal")
    with db._connection() as link:
        link.executescript("DROP INDEX IF EXISTS split_lines; PRAGMA user_version=2;")
    with pytest.raises(ValueError, match="8-bit"):
        Index(db.path, bits=4)
    with sqlite3.connect(db.path) as link:
        assert link.execute("PRAGMA user_version").fetchone() == (2,)
    after = Index(db.path)
    assert before.hits == after.search("clock_id", mode="literal").hits
    assert after.search("clock_id", mode="identifier").hits[0].source_revision == 1
    with after._connection() as link:
        assert link.execute("PRAGMA user_version").fetchone() == (3,)
        assert "split_lines" in str(
            link.execute(
                "EXPLAIN QUERY PLAN SELECT key,id FROM chunks WHERE col>1 AND box IS NULL ORDER BY key,id"
            ).fetchall()
        )
    assert after.check(deep=True) == before.revision


def test_racing_first_opens(tmp_path):
    from threading import Barrier

    count = 10
    with ThreadPoolExecutor(count) as workers:
        for i in range(4):
            path = tmp_path / f"cold-{i}.db"
            ready = Barrier(count)

            def start(_n, path=path, ready=ready):
                ready.wait(timeout=30)
                return Index(path)

            handles = list(workers.map(start, range(count)))
            assert handles[0].put("source", "current") == 1
            assert all(h.revision == 1 for h in handles)
            assert handles[-1].check(deep=True) == 1
