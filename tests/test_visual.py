"""Storage test doubles use colors. Real CLIP image retrieval is checked separately."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from liveindex import Conflict, Index
from liveindex.ingest import sync, verified_bytes
from liveindex.server import source, sources
from liveindex.visual import VisualIndex


class Color:
    fingerprint = "unit-test-rgb"
    dimensions = 3

    def image(self, image):
        return np.asarray(image).mean(axis=(0, 1))

    def text(self, text):
        return [1, 0, 0] if text == "red" else [0, 0, 1]


def test_visual_edits_and_navigation(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    monkeypatch.setattr("liveindex.ingest.extract_visual", lambda raw, kind: ([], ["no OCR text"]))
    root = tmp_path / "photos"
    root.mkdir()
    red = root / "a.png"
    blue = root / "b.png"
    image.new("RGB", (32, 32), "red").save(red)
    image.new("RGB", (32, 32), "blue").save(blue)
    index = VisualIndex(tmp_path / "db", vision=Color())
    sync(index, root)
    assert index.status()["visual_pages"] == 2
    answer = index.search("blue", mode="visual")
    hit = answer.hits[0]
    assert hit.key == str(blue) and hit.chunk < 0 and hit.page == 1
    assert hit.score == pytest.approx(1)
    params = {"chunk": [str(hit.chunk)], "revision": ["1"]}
    assert source(index, params)["digest"] == hit.digest
    assert source(index, params, True).startswith(b"\x89PNG")
    assert sources(index, {})["items"][0]["chunk"] < 0
    assert verified_bytes(index, hit.chunk, 1)[2] == blue.read_bytes()
    image.new("RGB", (32, 32), "red").save(blue)
    with pytest.raises(Conflict):
        verified_bytes(index, hit.chunk, 1)
    sync(index, root)
    assert index.check(deep=True) == 2
    assert all(h.score == 0 for h in index.search("blue", mode="visual").hits)
    assert index.rebuild() == 2
    assert index.delete(str(blue)) == 3
    assert len(index.search("blue", mode="visual").hits) == 1
    assert index.status()["visual_bytes"] == 6
    assert index.compact()["busy"] is False
    with pytest.raises(ValueError, match="Encoder mismatch"):
        Index(index.path)
    assert VisualIndex(index.path, vision=Color()).check(deep=True) == 3


def test_wrong_visual_identity_rolls_back(tmp_path):
    from liveindex.models import Region, Source

    index = VisualIndex(tmp_path / "v", vision=Color())
    s = Source.text("source", "immutable")
    index.apply([s])
    region = Region(Color.fingerprint, "other", 1, None, b"")
    with pytest.raises(ValueError, match="mismatch"):
        index.apply([replace(s, regions=(region,))])
    assert index.revision == 1
    assert index.check(deep=True) == 1


def test_reusable_image_buffer_cannot_be_overwritten_by_query(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    image = pytest.importorskip("PIL.Image")
    monkeypatch.setattr("liveindex.ingest.extract_visual", lambda raw, kind: ([], ["no OCR text"]))
    root = tmp_path / "photos"
    root.mkdir()
    image.new("RGB", (16, 16), "red").save(root / "red.png")

    class Reusing(Color):
        buffer = np.empty(3, dtype=np.float32)

        def image(self, pixels):
            self.buffer[:] = super().image(pixels)
            return self.buffer

        def text(self, text):
            self.buffer[:] = super().text(text)
            return self.buffer

    released, resume, lock = Event(), Event(), Lock()

    class InterleavedLock:
        def __enter__(self):
            lock.acquire()

        def __exit__(self, *_):
            first = not released.is_set()
            lock.release()
            if first:
                released.set()
                assert resume.wait(20)

    index = VisualIndex(tmp_path / "images.db", vision=Reusing())
    index._image_lock = InterleavedLock()
    with ThreadPoolExecutor(1) as pool:
        ingest = pool.submit(sync, index, root)
        try:
            assert released.wait(20)
            assert not index.search("blue", mode="visual").hits
        finally:
            resume.set()
        assert ingest.result(20)["revision"] == 1
    assert index.check(deep=True) == 1
    assert index.search("red", mode="visual").hits[0].score == pytest.approx(1)
    assert index.search("blue", mode="visual").hits[0].score == pytest.approx(0)
