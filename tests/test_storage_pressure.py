"""Exercise rollback when a database or a rebuild's scratch space cannot grow."""

import errno
import sqlite3
import tempfile
from contextlib import contextmanager

import pytest

from liveindex import Index, Source


def warm_index(tmp_path):
    idx = Index(tmp_path / "notes.db", policy="retain")
    idx.apply([Source.text("remove", "obsolete_string"), Source.text("keep", "old_value")])
    assert idx.search("obsolete_string", mode="hybrid").hits[0].key == "remove"
    assert idx.delete("remove") == 2
    assert idx.search("old_value", mode="semantic").hits[0].key == "keep"
    return idx


def assert_intact(idx, revision):
    assert idx.check(deep=True) == revision
    for mode in ("identifier", "literal", "lexical", "hybrid", "semantic", "exact"):
        answer = idx.search("old_value", mode=mode, k=100)
        assert answer.revision == revision
        assert any(h.key == "keep" and h.text == "old_value" for h in answer.hits)
        assert not any(h.key in {"remove", "partial"} for h in answer.hits)
    for marker in ("incomplete_write", "obsolete_string"):
        assert not idx.search(marker, mode="literal").hits


def test_sqlite_full_mid_update(tmp_path, monkeypatch):
    idx = warm_index(tmp_path)
    open_writer = idx._writer

    @contextmanager
    def no_growth():
        with open_writer() as db:
            limit = db.execute("PRAGMA page_count").fetchone()[0]
            assert db.execute(f"PRAGMA max_page_count={limit}").fetchone()[0] == limit
            yield db

    with monkeypatch.context() as patch:
        patch.setattr(idx, "_writer", no_growth)
        with pytest.raises(sqlite3.DatabaseError) as err:
            idx.apply(
                [Source.text("partial", "incomplete_write " * 8192)],
                delete=["keep"],
                expected_revision=2,
            )
        assert err.value.sqlite_errorcode == sqlite3.SQLITE_FULL

    assert_intact(idx, 2)
    reopened = Index(idx.path)
    assert_intact(reopened, 2)
    assert reopened.put("keep", "after_retry", expected_revision=2) == 3
    assert idx.search("after_retry", mode="identifier").hits[0].key == "keep"
    assert not idx.search("old_value", mode="literal").hits


def test_rebuild_out_of_scratch_space(tmp_path, monkeypatch):
    idx = warm_index(tmp_path)
    assert idx.apply([Source.text(str(i), f"unrelated {i}") for i in range(45)]) == 3
    assert_intact(idx, 3)
    original = tempfile.TemporaryFile
    staged = []

    @contextmanager
    def short_of_space(*args, **kwargs):
        with original(*args, **kwargs) as file:
            staged.append(file)

            class Limited:
                def write(self, data):
                    if file.tell():
                        file.write(data[: len(data) // 2])
                        raise OSError(errno.ENOSPC, "No space left for staged vectors")
                    return file.write(data)

            yield Limited()

    with monkeypatch.context() as patch:
        patch.setattr("liveindex.storage.tempfile.TemporaryFile", short_of_space)
        with pytest.raises(OSError) as err:
            idx.rebuild()
        assert err.value.errno == errno.ENOSPC
    assert len(staged) == 1 and staged[0].closed
    assert idx.status()["generation"] == 0
    assert_intact(idx, 3)
    reopened = Index(idx.path)
    assert_intact(reopened, 3)
    assert reopened.rebuild() == 3
    assert not reopened.compact()["busy"]
    assert idx.status()["generation"] == 1
    assert_intact(idx, 3)
