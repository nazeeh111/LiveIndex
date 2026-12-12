"""Native controls. Internal record IDs are immutable even when a source key is reused."""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
from collections import Counter
from contextlib import contextmanager

import numpy as np

from liveindex import Index, Part, Portable, Source
from liveindex.encoders import normalized
from liveindex.leann import BoundedEmbeddings, Graph
from liveindex.search import _lexical, literal_boost

K = 10
LIVE = {
    "live8": (8, "adaptive", "semantic", None),
    "live4": (4, "adaptive", "semantic", None),
    "live-recompute": (8, "recompute", "semantic", None),
    "live-lru": (8, "lru", "semantic", None),
    "live-retain": (8, "retain", "semantic", None),
    "live-rerank": (8, "adaptive", "semantic", 58),
    "live-packed": (8, "recompute", "semantic", 0),
    "live-hybrid": (8, "adaptive", "hybrid", None),
}
CONTROLS = (
    "leann-stored",
    "leann-compact",
    "leann-pruned",
    "leann-cache",
    "faiss-sq8",
    "hnswlib",
    "hybrid",
    "delta",
)


def encoder(name):
    if name == "minilm":
        from liveindex.minilm import MiniLM

        return MiniLM(".work/model")
    if name == "apple":
        from liveindex.apple import Apple

        return Apple()
    if name == "portable":
        return Portable()
    raise ValueError(name)


class Counted:
    def __init__(self, model):
        self.model = model
        self.fingerprint = model.fingerprint
        self.dimensions = model.dimensions
        self.calls = self.rows = 0
        self.lock = threading.Lock()

    def encode(self, texts):
        with self.lock:
            self.calls += 1
            self.rows += len(texts)
            return self.model.encode(texts)


class Pinned(Index):
    """Expose an event after the production transaction pins its revision."""

    local = threading.local()

    @contextmanager
    def _snapshot(self):
        with super()._snapshot() as pair:
            if gate := getattr(self.local, "gate", None):
                gate()
            yield pair


def source(docs, key, rid):
    doc = docs[rid]
    return Source(
        str(key),
        (Part(doc["text"], doc["line"]),),
        doc["digest"],
        len(doc["text"].encode()),
        doc["kind"],
    )


class Live:
    def __init__(
        self, root, name, model, docs, n, *, cache_bytes=None, release_defaults=False, **options
    ):
        bits, policy, self.mode, self.refine = LIVE[name]
        budget = (n if policy == "retain" else max(1, n // 8)) * model.dimensions * 4
        if release_defaults:
            assert name in ("live8", "live-hybrid") and cache_bytes is None and not options
            self.index = Pinned(root / "live.db", encoder=model)
        else:
            options.setdefault("read_grace_ms", 0)  # Replay 1 used no grace period.
            self.index = Pinned(
                root / "live.db",
                encoder=model,
                bits=bits,
                policy=policy,
                cache_bytes=budget if cache_bytes is None else cache_bytes,
                **options,
            )
        self.docs = docs
        self.maintenance = 0
        self.rebuilds = 0
        # Retain one connection between requests, as a long-running app can.
        self.keep = sqlite3.connect(self.index.path)

    def edit(self, updates, deleted):
        return self.index.apply(
            (source(self.docs, key, rid) for key, rid in updates), delete=[str(k) for k in deleted]
        )

    def visible(self, updates, deleted):
        with self.index._snapshot() as (db, revision):
            for key, rid in updates:
                assert db.execute(
                    "SELECT digest,at FROM sources WHERE key=?", (str(key),)
                ).fetchone() == (self.docs[rid]["digest"], revision)
            for key in deleted:
                assert not db.execute("SELECT 1 FROM sources WHERE key=?", (str(key),)).fetchone()
            return revision

    def maintain(self):
        self.maintenance += 1
        if self.maintenance % 2 == 0:
            self.index.rebuild()
            self.rebuilds += 1
            return "rebuild"
        return "compact-busy" if self.index.compact()["busy"] else "compact"

    def search(self, text, gate=None):
        self.index.local.gate = gate
        try:
            result = self.index.search(text, k=K, mode=self.mode, refine=self.refine)
            assert not result.gaps
            return result.revision, [
                (int(h.key), h.digest, h.source_revision, h.line, h.text) for h in result.hits
            ]
        finally:
            self.index.local.gate = None

    def stats(self):
        info = self.index.status()
        return {
            "cache": info["cache"],
            "encoded": info["encoded"],
            "rebuilds": self.rebuilds,
            "code_bytes": info["code_bytes"],
            "scan_cache": info["scan_cache"],
            "read_grace_ms": info["read_grace_ms"],
            "encoder_batch_size": info["encoder_batch_size"],
        }

    def close(self):
        self.keep.close()


class Control:
    """Single writer. Serialize queries with native mutations for engines without MVCC."""

    def __init__(self, root, name, model, docs, n):
        self.root = root
        self.name = name
        self.model = model
        self.docs = docs
        self.n = n
        self.current = {}
        self.lock = threading.RLock()
        self.revision = 0
        self.rebuilds = 0
        self.serial = 0
        self.graph = None
        self.base_ids = []
        self.obsolete = set()
        self.tail = {}
        self.counts = Counter()
        self.service = (
            BoundedEmbeddings(model, n // 2 * model.dimensions * 4)
            if name == "leann-cache"
            else None
        )
        self.db = sqlite3.connect(
            root / "sources.db", isolation_level=None, check_same_thread=False
        )
        self.db.executescript("""PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
            CREATE TABLE docs (key INTEGER PRIMARY KEY, rid INTEGER UNIQUE, digest TEXT, at INTEGER, line INTEGER, body TEXT);
            CREATE TABLE state (revision INTEGER);
            INSERT INTO state VALUES(0);""")
        if name == "hybrid":
            self.db.execute(
                "CREATE VIRTUAL TABLE words USING fts5(body,content='docs',content_rowid='key',tokenize='unicode61 remove_diacritics 2')"
            )
        if name in ("faiss-sq8", "hybrid", "delta"):
            import faiss

            faiss.omp_set_num_threads(1)
            self.faiss = faiss
        elif name == "hnswlib":
            import hnswlib

            self.hnswlib = hnswlib

    def _embed(self, ids, why):
        self.counts[why] += len(ids)
        return normalized(self.model, [self.docs[i]["text"] for i in ids])

    def _rebuild(self, why):
        ids = list(self.current.values())
        data = self._embed(ids, why)
        if self.graph is not None:
            self.rebuilds += 1
        if self.name.startswith("leann"):
            policy = self.name.split("-")[1]
            self.serial += 1
            path = self.root / f"generation-{self.serial}"
            if self.service:
                callback = self.service.bind(self.revision, [self.docs[i]["text"] for i in ids])
                policy = "compact"
            else:

                def callback(nodes):
                    return self._embed([ids[i] for i in nodes], "rerank")

            graph = Graph(path, data, [str(i) for i in ids], policy, callback)
            if self.graph is not None:
                old = self.graph.path.parent
                self.graph.close()
                shutil.rmtree(old)
            self.graph = graph
        elif self.name == "hnswlib":
            self.graph = self.hnswlib.Index(space="ip", dim=self.model.dimensions)
            self.graph.init_index(
                max_elements=self.n,
                ef_construction=200,
                M=32,
                random_seed=17,
                allow_replace_deleted=True,
            )
            self.graph.add_items(data, ids, num_threads=1)
            self.graph.set_ef(64)
            self.graph.set_num_threads(1)
        elif self.name == "delta":
            self.graph = self.faiss.IndexFlatIP(self.model.dimensions)
            self.graph.add(data)
        else:
            faiss = self.faiss
            quant = faiss.IndexScalarQuantizer(
                self.model.dimensions, faiss.ScalarQuantizer.QT_8bit, faiss.METRIC_INNER_PRODUCT
            )
            self.graph = faiss.IndexIDMap2(quant)
            self.graph.train(data)
            self.graph.add_with_ids(data, np.asarray(ids, dtype=np.int64))
        self.base_ids = ids
        self.obsolete.clear()
        self.tail.clear()
        if not self.name.startswith("leann"):
            self._checkpoint()

    def _checkpoint(self):
        staging = self.root / "index.next"
        if self.name == "hnswlib":
            self.graph.save_index(str(staging))
        else:
            self.faiss.write_index(self.graph, str(staging))
        with staging.open("rb") as f:
            os.fsync(f.fileno())
        staging.replace(self.root / "index.bin")
        if self.name == "delta":
            np.asarray(self.base_ids, dtype="<i8").tofile(self.root / "labels.bin")

    def _change(self, new, old):
        if self.graph is None or self.name in ("leann-pruned", "leann-compact", "leann-cache"):
            self._rebuild("write")
            return
        vec = self._embed(new, "write")
        if self.name == "hnswlib":
            for rid in old:
                self.graph.mark_deleted(rid)
            self.graph.add_items(vec, new, num_threads=1, replace_deleted=True)
        elif self.name == "delta":
            for rid in old:
                if self.tail.pop(rid, None) is None:
                    self.obsolete.add(rid)
            for rid, row in zip(new, vec, strict=True):
                self.tail[rid] = row.copy()
        elif self.name == "leann-stored":
            from leann_backend_hnsw import faiss

            self.obsolete.update(old)
            native = self.graph.searcher
            native._index.add(len(vec), faiss.swig_ptr(vec))
            native._id_map.extend(str(i) for i in new)
            self.graph.keys.extend(str(i) for i in new)
        else:
            assert self.graph.remove_ids(np.asarray(old, dtype=np.int64)) == len(old)
            self.graph.add_with_ids(vec, np.asarray(new, dtype=np.int64))

    def edit(self, updates, deleted):
        with self.lock:
            self.revision += 1
            old = []
            for key in [*deleted, *(k for k, _ in updates)]:
                if key in self.current:
                    old.append(self.current.pop(key))
            self.current.update(updates)
            self._change([i for _, i in updates], old)
            self.db.execute("BEGIN IMMEDIATE")
            for key in [*deleted, *(k for k, _ in updates)]:
                if self.name == "hybrid":
                    self.db.execute(
                        "INSERT INTO words(words,rowid,body) SELECT 'delete',key,body FROM docs WHERE key=?",
                        (key,),
                    )
                self.db.execute("DELETE FROM docs WHERE key=?", (key,))
            self.db.executemany(
                "INSERT INTO docs VALUES(?,?,?,?,?,?)",
                (
                    (
                        key,
                        rid,
                        self.docs[rid]["digest"],
                        self.revision,
                        self.docs[rid]["line"],
                        self.docs[rid]["text"],
                    )
                    for key, rid in updates
                ),
            )
            if self.name == "hybrid":
                self.db.executemany(
                    "INSERT INTO words(rowid,body) VALUES(?,?)",
                    ((key, self.docs[rid]["text"]) for key, rid in updates),
                )
            self.db.execute("UPDATE state SET revision=?", (self.revision,))
            self.db.commit()
            return self.revision

    def visible(self, updates, deleted):
        with self.lock:
            for key, rid in updates:
                assert self.db.execute(
                    "SELECT rid,digest,at FROM docs WHERE key=?", (key,)
                ).fetchone() == (rid, self.docs[rid]["digest"], self.revision)
            for key in deleted:
                assert not self.db.execute("SELECT 1 FROM docs WHERE key=?", (key,)).fetchone()
            return self.revision

    def maintain(self):
        with self.lock:
            if self.name in ("leann-stored", "delta"):
                self._rebuild("maintenance")
                return "rebuild"
            if self.name.startswith("leann"):
                self.db.execute("VACUUM")
                return "compact"
            self._checkpoint()
            return "checkpoint"

    def _neighbors(self, vector, n):
        q = vector.reshape(1, -1)
        if self.name == "hnswlib":
            return self.graph.knn_query(q, k=n, num_threads=1)[0][0].tolist()
        if self.name.startswith("leann"):
            # Released HNSW has no native delete. Adaptively overfetch for the append policy.
            amount = n
            while True:
                hits = self.graph.search(vector, amount)
                valid = [int(k) for k, _ in hits if int(k) not in self.obsolete]
                if len(valid) >= n or amount == len(self.graph.keys):
                    return valid[:n]
                amount = min(amount * 2, len(self.graph.keys))
        if self.name == "delta":
            distances, labels = self.graph.search(
                q, min(len(self.base_ids), n + len(self.obsolete))
            )
            choices = [
                (float(d), self.base_ids[i])
                for d, i in zip(distances[0], labels[0], strict=True)
                if self.base_ids[i] not in self.obsolete
            ]
            if self.tail:
                tail_scores = np.stack(list(self.tail.values())) @ vector
                choices.extend(zip(tail_scores.tolist(), self.tail, strict=True))
            return [rid for _, rid in sorted(choices, key=lambda x: (-x[0], x[1]))[:n]]
        return self.graph.search(q, n)[1][0].tolist()

    def search(self, text, gate=None):
        with self.lock:
            if gate:
                gate()
            self.counts["query"] += 1
            vector = normalized(self.model, [text])[0]
            ids = self._neighbors(vector, 24 if self.name == "hybrid" else K)
            if self.name == "hybrid":
                fused = Counter()
                for rank, rid in enumerate(ids, 1):
                    key = self.db.execute("SELECT key FROM docs WHERE rid=?", (rid,)).fetchone()
                    if key:
                        fused[key[0]] += 1 / (40 + rank)
                for rank, (key, _) in enumerate(_lexical(self.db, text, 24), 1):
                    fused[key] += 1 / (40 + rank)
                for key in fused:
                    fused[key] += literal_boost(self.docs[self.current[key]]["text"], text)
                ids = [
                    self.current[k]
                    for k in sorted(fused, key=lambda k: (-fused[k], self.current[k]))[:K]
                ]
            hits = []
            for rid in ids:
                row = self.db.execute(
                    "SELECT key,digest,at,line,body FROM docs WHERE rid=?", (rid,)
                ).fetchone()
                if row is None:
                    hits.append((-1, "", 0, 0, ""))
                else:
                    hits.append(row)
            return self.revision, hits

    def stats(self):
        return {
            "cache": self.service.cache.stats() if self.service else {},
            "encoded": dict(self.counts),
            "rebuilds": self.rebuilds,
            "obsolete": len(self.obsolete),
            "delta": len(self.tail),
        }

    def close(self):
        if self.name.startswith("leann"):
            self.graph.close()
        self.db.close()
