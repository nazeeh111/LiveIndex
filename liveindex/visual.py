"""An optional second embedding space for page pixels. Shares the source transaction."""

from __future__ import annotations

import io
import json
import threading
import time
from dataclasses import replace
from hashlib import sha256

import numpy as np

from .encoders import Portable
from .media import _PDF_LOCK, render
from .models import Hit, Region, Results
from .search import Index


class _Paired:
    def __init__(self, encoder, vision):
        self.base = encoder
        self.vision = vision
        self.dimensions = encoder.dimensions
        self.preferred_batch_size = getattr(encoder, "preferred_batch_size", 32)

    @property
    def fingerprint(self):
        return self.base.fingerprint + "+" + self.vision.fingerprint

    def encode(self, texts):
        return self.base.encode(texts)


def _unit(vector, dimensions):
    array = np.asarray(vector, dtype=np.float32)
    if array.shape != (dimensions,) or not np.isfinite(array).all():
        raise ValueError("Unexpected image model output")
    norm = np.linalg.norm(array)
    if not np.isfinite(norm) or norm <= 0:
        raise ValueError("Invalid image vector")
    return array / norm


def _pages(raw, kind):
    if kind == "image":
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as image:
            return getattr(image, "n_frames", 1)
    import pypdfium2

    with _PDF_LOCK, pypdfium2.PdfDocument(raw) as doc:
        return len(doc)


class VisualIndex(Index):
    """Store page vectors once in fp16. Text queries retain the original encoder and codec."""

    def __init__(self, path, *, vision, encoder=None, **kwargs):
        self.vision = vision
        self._image_lock = threading.Lock()
        super().__init__(path, encoder=_Paired(encoder or Portable(), vision), **kwargs)
        with self._connection() as db:
            initialized = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='regions'"
            ).fetchone()
        if not initialized:
            with self._writer() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS regions(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT NOT NULL REFERENCES sources(key) ON DELETE CASCADE,
                    digest TEXT NOT NULL, page INTEGER NOT NULL CHECK(page>0), box TEXT,
                    feature BLOB NOT NULL)""")
                db.execute("CREATE INDEX IF NOT EXISTS by_page ON regions(key,page)")
                db.commit()

    def attach_regions(self, source, raw):
        if sha256(raw).hexdigest() != source.digest:
            raise ValueError("Source bytes changed before visual encoding")
        regions = []
        issues = [source.issue] if source.issue else []
        try:
            from PIL import Image

            n = _pages(raw, source.kind)
            for number in range(1, n + 1):
                image_bytes = render(raw, source.kind, number, pixels=1024)
                with Image.open(io.BytesIO(image_bytes)) as image:
                    with self._image_lock:
                        # Some encoder implementations lend the same output buffer
                        # to image and text calls. Take ownership before releasing it.
                        vector = _unit(
                            self.vision.image(image.convert("RGB")), self.vision.dimensions
                        )
                    packed = vector.astype("<f2").tobytes()
                    regions.append(
                        Region(self.vision.fingerprint, source.digest, number, None, packed)
                    )
        except (RuntimeError, ImportError, OSError, ValueError, EOFError) as exc:
            issues.append(
                f"Image encoding incomplete after {len(regions)} pages ({type(exc).__name__})"
            )
        return replace(source, regions=tuple(regions), issue="; ".join(issues) or None)

    def _save_regions(self, db, changed):
        for item in changed:
            for region in item.regions:
                if region.model != self.vision.fingerprint or region.digest != item.digest:
                    raise ValueError("Visual source or model mismatch")
                self._validate(region.vector)
                db.execute(
                    "INSERT INTO regions(key,digest,page,box,feature) VALUES(?,?,?,?,?)",
                    (
                        item.key,
                        item.digest,
                        region.page,
                        json.dumps(region.box) if region.box else None,
                        region.vector,
                    ),
                )

    def _validate(self, raw):
        vec = np.frombuffer(raw, dtype="<f2")
        if len(vec) != self.vision.dimensions or not np.isclose(
            np.linalg.norm(vec.astype(np.float32)), 1, atol=0.002
        ):
            raise ValueError("Invalid stored visual vector")

    def _check_regions(self, db):
        for raw, digest, expected in db.execute(
            "SELECT feature,r.digest,s.digest FROM regions r JOIN sources s USING(key)"
        ):
            self._validate(raw)
            if digest != expected:
                raise ValueError("Image vector belongs to a different source version")

    def _visual_status(self, db):
        count, size = db.execute(
            "SELECT count(*),coalesce(sum(length(feature)),0) FROM regions"
        ).fetchone()
        return {"vision": self.vision.fingerprint, "visual_pages": count, "visual_bytes": size}

    @staticmethod
    def first_region(db, key):
        return db.execute("SELECT -min(id) FROM regions WHERE key=?", (key,)).fetchone()[0]

    @staticmethod
    def _locate(db, chunk):
        if chunk > 0:
            return Index._locate(db, chunk)
        return db.execute(
            """SELECT key,root,s.kind,s.digest,at,page,box,1,1,'Visual match'
            FROM regions r JOIN sources s USING(key) WHERE r.id=? AND s.digest=r.digest""",
            (-chunk,),
        ).fetchone()

    def search(self, query, *, k=10, mode="hybrid", refine=None):
        if mode != "visual":
            return super().search(query, k=k, mode=mode, refine=refine)
        if (
            not isinstance(query, str)
            or not query.strip()
            or "\0" in query
            or len(query) > 4096
            or not 1 <= k <= 1000
        ):
            raise ValueError("Expected a nonempty visual query and k in 1..1000")
        begin = time.perf_counter()
        with self._snapshot() as (db, revision):
            with self._image_lock:
                q = _unit(self.vision.text(query), self.vision.dimensions)
            best = []
            cur = db.execute("SELECT id,feature FROM regions ORDER BY id")
            while batch := cur.fetchmany(512):
                matrix = np.frombuffer(b"".join(raw for _, raw in batch), dtype="<f2")
                matrix = matrix.reshape(len(batch), self.vision.dimensions).astype(np.float32)
                scores = (matrix @ q) / np.linalg.norm(matrix, axis=1)
                best.extend((float(s), row[0]) for s, row in zip(scores, batch, strict=True))
                best.sort(key=lambda pair: (-pair[0], pair[1]))
                del best[k:]
            hits = []
            for score, rid in best:
                row = self._locate(db, -rid)
                if not row:
                    raise RuntimeError("Inconsistent visual region")
                key, root, kind, digest, at, page, box, line, col, body = row
                hits.append(
                    Hit(
                        key,
                        digest,
                        kind,
                        at,
                        -rid,
                        body,
                        score,
                        line,
                        col,
                        page,
                        tuple(json.loads(box)) if box else None,
                        0,
                        0,
                        root,
                    )
                )
            gaps = len(self._gaps(db))
        return Results(revision, gaps, tuple(hits), (time.perf_counter() - begin) * 1000)
