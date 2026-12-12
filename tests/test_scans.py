from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from liveindex import Index, Source
from liveindex.encoders import Portable


class Small(Portable):
    dimensions = 13
    fingerprint = "small-13-v1"


def rows(n):
    return [Source.text(f"item/{i}", f"Drift reading {i} at the pier") for i in range(n)]


@pytest.mark.parametrize("bits", [4, 8])
@pytest.mark.parametrize("budget", [0, 1, 52000, 150000])
def test_prefix_and_remainder_equal_streaming(tmp_path, bits, budget):
    db = tmp_path / "index.db"
    cached = Index(db, encoder=Small(), bits=bits, scan_cache_bytes=budget)
    plain = Index(db, encoder=Small())
    cached.apply(rows(4140))
    for q in ["reading 75", "a pier", "the next drift"]:
        assert cached.search(q).hits == plain.search(q).hits
        assert cached.status()["scan_cache"]["payload_bytes"] <= budget
    before = cached.scans.stats()
    if budget == 52000:
        assert before["hits"] == 2 and not before["complete"]
    if budget == 150000:
        assert before["hits"] == 2 and before["complete"]
    # Make holes inside and beyond the cached prefix, including a whole empty block.
    plain.apply([Source.text("item/4", "lake")], delete=[f"item/{i}" for i in range(10, 900)])
    assert cached.status()["scan_cache"]["payload_bytes"] == 0
    for q in ["lake", "reading", "distant"]:
        assert (
            cached.search(q, k=90, mode="semantic").hits
            == plain.search(q, k=90, mode="semantic").hits
        )
    cached.rebuild()
    assert cached.status()["scan_cache"]["payload_bytes"] == 0
    assert cached.search("lake").hits == plain.search("lake").hits
    plain.rebuild()
    assert cached.status()["scan_cache"]["payload_bytes"] == 0
    assert cached.check(deep=True) == 2


def test_stale_scan_cannot_publish_after_delete(tmp_path, monkeypatch):
    index = Index(tmp_path / "data", scan_cache_bytes=10**6)
    index.put("first", "first edition")
    ready, resume = Event(), Event()
    original = index.scans.read

    def intercept(db, revision):
        for batch in original(db, revision):
            if revision == 1:
                ready.set()
                assert resume.wait(15)
            yield batch

    monkeypatch.setattr(index.scans, "read", intercept)
    with ThreadPoolExecutor(1) as pool:
        old = pool.submit(index.search, "edition", mode="semantic")
        assert ready.wait(15)
        try:
            index.apply([Source.text("new", "second edition")], delete=["first"])
            latest = index.search("edition", mode="semantic")
            assert [h.key for h in latest.hits] == ["new"]
        finally:
            resume.set()
        assert old.result(15).hits[0].key == "first"
    assert index.search("edition", mode="semantic").hits == latest.hits
    assert index.scans.stats()["hits"] == 1


def test_canceled_population_and_grace_bounds(tmp_path):
    for extra in [
        {"read_grace_ms": float("nan")},
        {"read_grace_ms": 1001},
        {"scan_cache_bytes": -1},
    ]:
        with pytest.raises(ValueError):
            Index(tmp_path / "bad", **extra)
    assert not (tmp_path / "bad").exists()
    index = Index(tmp_path / "data", scan_cache_bytes=10**6, read_grace_ms=2)
    index.put("first", "retained")
    with index._snapshot() as (db, rev):
        it = index.scans.read(db, rev)
        assert next(it)
        it.close()
        assert not index.scans.loading
    # A constant stream of readers must not hold the background operation forever.
    with index._searching_now(), ThreadPoolExecutor(1) as pool:
        assert pool.submit(index.put, "other", "updated").result(10) == 2
    assert index.search("other").revision == 2
    assert index.scans.stats()["complete"]


def test_default_and_explicit_payload_budgets(tmp_path):
    from liveindex.cli import command, open_index

    mib = 1024**2
    db = str(tmp_path / "index")
    for options, full, packed, grace in [
        ([], 4, 4, 40),
        (["--cache-mib", "0"], 0, 0, 40),
        (["--cache-mib", "1.5", "--read-grace-ms", "0"], 1.5, 0, 0),
        (["--cache-mib", "8", "--scan-cache-mib", "24"], 8, 24, 40),
    ]:
        config = command().parse_args(["--db", db, *options, "status"])
        status = open_index(config).status()
        assert status["cache"]["budget_bytes"] == full * mib
        assert status["scan_cache"]["budget_bytes"] == packed * mib
        assert status["read_grace_ms"] == grace
    assert Index(db).scans.budget == Index(db).cache.budget == 4 * mib
    assert not Index(db, cache_bytes=0).scans.budget
