"""Exercise the released LEANN native search and CSR builder using a controlled encoder.

This is a client of LEANN's MessagePack protocol. No patched native code, remote
inference or substitute graph. The serving policy is an explicit experimental variable.
"""

from __future__ import annotations

import json
import threading
from hashlib import sha256
from pathlib import Path

import numpy as np

from .encoders import normalized
from .vectors import VectorCache


class BoundedEmbeddings:
    """Cross-request cache for LEANN's normalized inner-product recomputation path.

    Bind a corpus revision in native node order. Old graphs keep their original
    text and can finish, but cannot refill or observe the newer cache generation.
    """

    def __init__(self, encoder, budget_bytes, policy="adaptive"):
        self.encoder = encoder
        self.cache = VectorCache(encoder.dimensions, budget_bytes, policy)
        self._lock = threading.Lock()

    def bind(self, revision, texts):
        corpus = tuple(texts)
        if not corpus or any(not isinstance(t, str) or not t for t in corpus):
            raise ValueError("Expected a non-empty text collection")
        keys = tuple(sha256(t.encode()).digest() for t in corpus)
        with self.cache.lock:
            if revision <= self.cache.revision:
                raise ValueError("Bind each successive generation with a larger revision")
            removed = (self.cache.hot.keys() | self.cache.cold.keys()) - set(keys)
            self.cache.advance(revision, removed)

        def embed(ids):
            if any(type(i) is not int or not 0 <= i < len(keys) for i in ids):
                raise ValueError("Unknown graph node")
            if not ids:
                return np.empty((0, self.encoder.dimensions), dtype=np.float32)
            output = np.empty((len(ids), self.encoder.dimensions), dtype=np.float32)
            missing = {}
            for pos, i in enumerate(ids):
                value = self.cache.get(revision, keys[i])
                if value is None:
                    missing.setdefault(i, []).append(pos)
                else:
                    output[pos] = value
            if missing:
                with self._lock:
                    vectors = normalized(self.encoder, [corpus[i] for i in missing])
                for (i, positions), vec in zip(missing.items(), vectors, strict=True):
                    self.cache.put(revision, keys[i], vec)
                    output[positions] = vec
            return output

        return embed


class Endpoint:
    def __init__(self, embed):
        self.embed = embed
        self.error = None
        self.requests = self.nodes = 0
        self.stop = threading.Event()
        self.started = threading.Event()
        self.worker = threading.Thread(target=self._serve, daemon=True)
        self.worker.start()
        if not self.started.wait(10):
            raise RuntimeError("LEANN embedding service failed to bind")

    def _serve(self):
        import msgpack
        import zmq

        with zmq.Context() as ctx, ctx.socket(zmq.REP) as sock:
            self.port = sock.bind_to_random_port("tcp://127.0.0.1")
            self.started.set()
            while not self.stop.is_set():
                if not sock.poll(50):
                    continue
                try:
                    request = msgpack.unpackb(sock.recv())
                    ids = request[0]
                    self.requests += 1
                    self.nodes += len(ids)
                    vectors = self.embed(ids)
                    if len(request) == 2:
                        result = [(-vectors @ np.array(request[1], dtype=np.float32)).tolist()]
                    else:
                        result = [list(vectors.shape), vectors.ravel().tolist()]
                except Exception as exc:  # noqa: BLE001 - defer encoder failure to the calling thread
                    self.error = exc
                    result = [[]]
                sock.send(msgpack.packb(result, use_single_float=True))

    def close(self):
        self.stop.set()
        self.worker.join(timeout=5)
        if self.worker.is_alive():
            raise RuntimeError("LEANN endpoint did not shut down")
        if self.error:
            raise self.error


class Graph:
    """Build one independent LEANN backend generation in a fresh directory.

    Supply normalized float32 rows in the same order as the bound encoder.
    This low-level client writes a backend graph, not a high-level LEANN project.
    """

    def __init__(self, directory: Path, data, keys, policy, embed=None):
        from leann_backend_hnsw.hnsw_backend import HNSWBuilder, HNSWSearcher

        directory = Path(directory)
        directory.mkdir(exist_ok=True, parents=True)
        if any(directory.iterdir()):
            raise ValueError("Use an empty directory for a graph generation")
        if policy not in {"stored", "compact", "pruned"} or (policy != "stored" and embed is None):
            raise ValueError("Pruned graphs require a passage encoder")
        if not len(keys) or len(keys) != len(data) or len(set(keys)) != len(keys):
            raise ValueError("Each vector must have one distinct key")
        if any(
            not isinstance(k, str) or not k or k == "-1" or "\n" in k or "\r" in k for k in keys
        ):
            raise ValueError("Graph keys must be single-line strings")
        if data.dtype != np.float32 or not data.flags.c_contiguous or data.ndim != 2:
            raise ValueError("Expected contiguous float32 matrix")
        self._lock = threading.Lock()
        self._closed = False
        self.policy = policy
        self.path = directory / "graph.leann"
        self.keys = list(keys)
        self.pruned = policy != "stored"
        self.compact = policy == "compact"
        options = {
            "distance_metric": "mips",
            "dimensions": data.shape[1],
            "is_recompute": self.pruned,
            "is_compact": self.compact,
            "M": 32,
            "efConstruction": 200,
        }
        HNSWBuilder(**options).build(data, self.keys, str(self.path))
        meta = {
            "backend_name": "hnsw",
            "backend_kwargs": options,
            "dimensions": data.shape[1],
            "is_pruned": self.pruned,
            "is_compact": self.compact,
            "embedding_model": "controlled",
        }
        Path(str(self.path) + ".meta.json").write_text(json.dumps(meta))
        self.searcher = HNSWSearcher(str(self.path))
        self.endpoint = Endpoint(embed) if self.pruned else None

    def search(self, vector, k):
        with self._lock:
            if self._closed:
                raise RuntimeError("Graph is closed")
            if not 1 <= k <= len(self.keys) or vector.shape != (self.searcher.dimensions,):
                raise ValueError("Incompatible query shape or k")
            return self._search(np.ascontiguousarray(vector, dtype=np.float32), k)

    def _search(self, vector, k):
        raw = self.searcher.search(
            vector.reshape(1, -1),
            top_k=k,
            complexity=64,
            recompute_embeddings=self.pruned,
            zmq_port=self.endpoint.port if self.pruned else None,
        )
        if self.endpoint and self.endpoint.error:
            raise self.endpoint.error
        return [
            (key, float(score))
            for key, score in zip(raw["labels"][0], raw["distances"][0], strict=True)
            if key != "-1"
        ]

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self.searcher = None
                if self.endpoint:
                    self.endpoint.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
