"""Packed symmetric codes with streaming selection and a byte-capped reranking cache."""

from __future__ import annotations

from collections import OrderedDict
from threading import RLock

import numpy as np


class Codec:
    """One scale per row. A block contains only live records, in increasing id order."""

    def __init__(self, dimensions: int, bits: int):
        if bits not in (4, 8) or dimensions < 1 or dimensions > 65536:
            raise ValueError("Use 4 or 8 bits and 1..65536 dimensions")
        self.dimensions, self.bits = dimensions, bits
        width = (dimensions * bits + 7) // 8
        self.dtype = np.dtype([("id", "<i8"), ("scale", "<f4"), ("code", "u1", width)])
        self.block_size = max(1, min(256, 32000 // self.dtype.itemsize))

    def pack(self, matrix: np.ndarray) -> np.ndarray:
        out = np.zeros(len(matrix), dtype=self.dtype)
        limit = (1 << (self.bits - 1)) - 1
        out["scale"] = np.max(np.abs(matrix), axis=1) / limit
        quant = np.rint(matrix / out["scale"][:, None]).clip(-limit, limit).astype(np.int8)
        if self.bits == 8:
            out["code"] = quant.view(np.uint8)
        else:
            codes = (quant + 8).astype(np.uint8)
            out["code"] = codes[:, ::2]
            out["code"][:, : self.dimensions // 2] |= codes[:, 1::2] << 4
        return out

    def rank(self, batches, query: np.ndarray, count: int) -> list[tuple[int, float, float]]:
        best = []
        for batch in batches:
            rows = np.frombuffer(batch, dtype=self.dtype)
            codes = rows["code"]
            if self.bits == 8:
                dots = np.einsum("ij,j->i", codes.view(np.int8), query, dtype=np.float32)
            else:
                dots = np.einsum("ij,j->i", codes & 15, query[::2], dtype=np.float32)
                dots += np.einsum(
                    "ij,j->i", codes[:, : self.dimensions // 2] >> 4, query[1::2], dtype=np.float32
                )
                dots -= 8 * query.sum()
            scores = dots * rows["scale"]
            if len(rows) <= count:
                chosen = range(len(rows))
            else:
                cutoff = np.partition(scores, -count)[-count]
                higher = np.flatnonzero(scores > cutoff)
                tied = np.flatnonzero(scores == cutoff)[: count - len(higher)]
                chosen = np.concatenate((higher, tied))
            best.extend(
                (int(rows["id"][i]), float(scores[i]), float(rows["scale"][i])) for i in chosen
            )
            best.sort(key=lambda item: (-item[1], item[0]))
            del best[count:]
        return best


class ScanCache:
    """Keep a byte-limited prefix of packed blocks for one SQLite snapshot.

    No locks across a database read or array operation. A late reader keeps
    immutable old bytes as long as it needs them and cannot publish them.
    """

    def __init__(self, budget: int, block_size: int):
        if type(budget) is not int or budget < 0:
            raise ValueError("Scan cache budget must be a nonnegative integer")
        self.budget = budget
        self.width = max(1, 2048 // block_size)
        self.lock = RLock()
        self.epoch = (-1, -1)
        self.prefix = ()
        self.last_slot = -1
        self.complete = self.loading = False
        self.payload = self.hits = self.misses = self.saved = 0

    def advance(self, epoch):
        with self.lock:
            if epoch > self.epoch:
                self.epoch = epoch
                self.prefix = ()
                self.last_slot = -1
                self.complete = self.loading = False
                self.payload = 0

    def _uncached(self, db, slot):
        cur = db.execute("SELECT data FROM blocks WHERE slot>? ORDER BY slot", (slot,))
        while batch := cur.fetchmany(self.width):
            yield b"".join(data for (data,) in batch)

    def read(self, db, revision):
        if not self.budget:
            yield from self._uncached(db, -1)
            return
        generation = db.execute("SELECT generation FROM state").fetchone()[0]
        epoch = (revision, generation)
        with self.lock:
            self.advance(epoch)
            current = self.epoch == epoch
            if current and self.prefix:
                self.hits += 1
                prefix, slot, complete = self.prefix, self.last_slot, self.complete
                self.saved += self.payload
                fill = False
            else:
                self.misses += 1
                prefix, slot, complete = (), -1, False
                fill = current and not self.loading
                if fill:
                    self.loading = True
        if not fill:
            yield from prefix
            if not complete:
                yield from self._uncached(db, slot)
            return

        prefix = []
        used = 0
        complete = True
        try:
            cur = db.execute("SELECT slot,data FROM blocks ORDER BY slot")
            while batch := cur.fetchmany(self.width):
                raw = b"".join(data for _, data in batch)
                if complete and used + len(raw) <= self.budget:
                    prefix.append(raw)
                    used += len(raw)
                    slot = batch[-1][0]
                else:
                    complete = False
                yield raw
            with self.lock:
                if self.epoch == epoch:
                    self.prefix = tuple(prefix)
                    self.last_slot, self.complete, self.payload = slot, complete, used
        finally:
            with self.lock:
                if self.epoch == epoch:
                    self.loading = False

    def stats(self):
        with self.lock:
            return {
                "budget_bytes": self.budget,
                "payload_bytes": self.payload,
                "hits": self.hits,
                "misses": self.misses,
                "reused_bytes": self.saved,
                "complete": self.complete,
            }


class VectorCache:
    """Protected and probationary LRU queues. A stale reader can never refill a newer epoch."""

    POLICIES = ("adaptive", "lru", "recompute", "retain")

    def __init__(self, dimensions: int, budget: int, policy: str):
        if policy not in self.POLICIES or budget < 0:
            raise ValueError("Unknown cache policy or negative budget")
        self.policy = policy
        self.budget = budget
        self.entry_size = dimensions * 4
        self.capacity = budget // self.entry_size if policy != "recompute" else 0
        self.protected = (self.capacity * 4 // 5) if policy == "adaptive" else 0
        self.revision = -1
        self.lock = RLock()
        self.cold = OrderedDict()
        self.hot = OrderedDict()
        self.hits = self.misses = self.evictions = self.invalidations = 0

    def _discard(self, ids=None):
        if ids is None:
            self.invalidations += len(self.hot) + len(self.cold)
            self.hot.clear()
            self.cold.clear()
        else:
            for key in ids:
                for queue in (self.hot, self.cold):
                    if queue.pop(key, None) is not None:
                        self.invalidations += 1

    def advance(self, revision: int, removed=None):
        with self.lock:
            if revision > self.revision:
                self._discard(removed if revision == self.revision + 1 else None)
                self.revision = revision

    def get(self, revision: int, key):
        with self.lock:
            self.advance(revision)
            if self.revision == revision:
                if key in self.hot:
                    self.hits += 1
                    self.hot.move_to_end(key)
                    return self.hot[key]
                if key in self.cold:
                    value = self.cold.pop(key)
                    self.hits += 1
                    if self.protected:
                        self.hot[key] = value
                        if len(self.hot) > self.protected:
                            old, vector = self.hot.popitem(last=False)
                            self.cold[old] = vector
                    else:
                        self.cold[key] = value
                    return value
            self.misses += 1
            return None

    def put(self, revision: int, key, value):
        if not self.capacity:
            return
        with self.lock:
            if revision != self.revision or key in self.hot or key in self.cold:
                return
            if len(self.hot) + len(self.cold) >= self.capacity:
                self.cold.popitem(last=False)
                self.evictions += 1
            # A row view would retain every other embedding in the encoder batch.
            self.cold[key] = np.asarray(value, dtype=np.float32).copy()

    def stats(self):
        with self.lock:
            size = len(self.cold) + len(self.hot)
            return {
                "policy": self.policy,
                "entries": size,
                "payload_bytes": size * self.entry_size,
                "budget_bytes": self.budget,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "invalidations": self.invalidations,
            }
