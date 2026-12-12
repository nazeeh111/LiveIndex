"""Exercise the released LEANN native search and CSR builder using a controlled encoder.

This is a client of LEANN's MessagePack protocol. No patched native code, remote
inference or substitute graph. The serving policy is an explicit experimental variable.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import msgpack
import numpy as np
import zmq
from leann_backend_hnsw.hnsw_backend import HNSWBuilder, HNSWSearcher


class Endpoint:
    def __init__(self, embed):
        self.embed = embed
        self.error = None
        self.batches = []
        self.stop = threading.Event()
        self.started = threading.Event()
        self.worker = threading.Thread(target=self._serve, daemon=True)
        self.worker.start()
        if not self.started.wait(10):
            raise RuntimeError("LEANN embedding service failed to bind")

    def _serve(self):
        with zmq.Context() as ctx, ctx.socket(zmq.REP) as sock:
            self.port = sock.bind_to_random_port("tcp://127.0.0.1")
            self.started.set()
            while not self.stop.is_set():
                if not sock.poll(50):
                    continue
                try:
                    request = msgpack.unpackb(sock.recv())
                    ids = request[0]
                    self.batches.append(len(ids))
                    vectors = self.embed(ids)
                    if len(request) == 2:
                        result = [(-vectors @ np.array(request[1], dtype=np.float32)).tolist()]
                    else:
                        result = [list(vectors.shape), vectors.ravel().tolist()]
                except Exception as exc:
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
    def __init__(self, directory: Path, data, keys, policy, embed=None):
        self.policy = policy
        self.path = directory / "graph.leann"
        self.keys = list(keys)
        self.pruned = policy != "stored"
        self.compact = policy == "compact"
        options = dict(
            distance_metric="mips",
            dimensions=data.shape[1],
            is_recompute=self.pruned,
            is_compact=self.compact,
            M=32,
            efConstruction=200,
        )
        HNSWBuilder(**options).build(data, self.keys, str(self.path))
        meta = dict(
            backend_name="hnsw",
            backend_kwargs=options,
            dimensions=data.shape[1],
            is_pruned=self.pruned,
            is_compact=self.compact,
            embedding_model="controlled",
        )
        Path(str(self.path) + ".meta.json").write_text(json.dumps(meta))
        self.searcher = HNSWSearcher(str(self.path))
        self.endpoint = Endpoint(embed) if self.pruned else None

    def search(self, vector, k):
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
        if self.endpoint:
            self.endpoint.close()
