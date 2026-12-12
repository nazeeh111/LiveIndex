"""Synthetic, development-only packed scan timings and process memory sanity checks."""

from __future__ import annotations

import json
import os
import random
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from liveindex.vectors import Codec

from .profile import environment
from .resources import peak_rss

N = 50000
DIM = 384


def linux_hwm():
    status = Path("/proc/self/status")
    if status.exists():
        for line in status.read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
    return None


def memory_probe():
    output = {}
    for mib in (1, 160):
        reserve = bytearray(mib * 1024**2)
        output[str(mib)] = json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "benchmarks.scan_probe", "memory-child"], text=True
            )
        )
        assert len(reserve)
        del reserve
    return output


def fixture(path, codec):
    rng = np.random.default_rng(313)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE blocks(slot INTEGER PRIMARY KEY,data BLOB NOT NULL)")
    cache = []
    for i in range(0, N, codec.block_size):
        mat = rng.standard_normal((min(codec.block_size, N - i), DIM), dtype=np.float32)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True)
        packed = codec.pack(mat)
        packed["id"] = np.arange(i + 1, i + 1 + len(mat))
        raw = packed.tobytes()
        cache.append((raw,))
        db.execute("INSERT INTO blocks VALUES(?,?)", (i, raw))
    db.commit()
    db.close()
    return cache


def dot(name, codes, q):
    if name == "cast":
        return np.einsum("ij,j->i", codes.astype(np.float32), q)
    if name == "blas":
        return codes.astype(np.float32) @ q
    if name == "chunk":
        values = np.empty(len(codes), np.float32)
        for n in range(0, len(codes), 256):
            values[n : n + 256] = np.einsum("ij,j->i", codes[n : n + 256].astype(np.float32), q)
        return values
    return np.einsum("ij,j->i", codes, q, dtype=np.float32)


def scan(codec, blocks, q, name, step):
    all_scores = []
    for n in range(0, len(blocks), step):
        rows = np.frombuffer(b"".join(b for (b,) in blocks[n : n + step]), dtype=codec.dtype)
        codes = rows["code"]
        if codec.bits == 8:
            score = dot(name, codes.view(np.int8), q)
        else:
            score = dot(name, codes & 15, q[::2]) + dot(name, codes >> 4, q[1::2]) - 8 * q.sum()
        all_scores.append(score * rows["scale"])
    return np.concatenate(all_scores)


def run():
    report = {
        "rows": N,
        "dimensions": DIM,
        "environment": environment(),
        "parent_mib": memory_probe(),
        "probes": [],
    }
    root = Path(".work/scan-probe")
    root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(159)
    for bits in (8, 4):
        codec = Codec(DIM, bits)
        path = root / f"codes-{bits}.db"
        cache = fixture(path, codec)
        for trial in range(10):
            q = rng.standard_normal(DIM, dtype=np.float32)
            q /= np.linalg.norm(q)
            reference = scan(codec, cache, q, "current", 2048 // codec.block_size)
            methods = [
                ("sql", "current"),
                ("mmap", "current"),
                ("memory", "current"),
                ("sql", "blas"),
                ("sql", "cast"),
                ("sql", "chunk"),
                ("memory", "blas"),
                ("memory", "cast"),
                ("memory", "chunk"),
            ]
            random.Random(51 + trial).shuffle(methods)
            for io, name in methods:
                start = time.perf_counter_ns()
                if io == "memory":
                    blocks = cache
                else:
                    connection = sqlite3.connect(path)
                    if io == "mmap":
                        connection.execute("PRAGMA mmap_size=536870912")
                    blocks = connection.execute("SELECT data FROM blocks ORDER BY slot").fetchall()
                    connection.close()
                split = time.perf_counter_ns()
                scores = scan(codec, blocks, q, name, 2048 // codec.block_size)
                end = time.perf_counter_ns()
                report["probes"].append(
                    {
                        "bits": bits,
                        "io": io,
                        "method": name,
                        "trial": trial,
                        "fetch_ms": (split - start) / 1e6,
                        "dot_ms": (end - split) / 1e6,
                        "total_ms": (end - start) / 1e6,
                        "max_abs_error": float(np.max(np.abs(scores - reference))),
                        "same_top": bool(
                            np.array_equal(np.argsort(-reference)[:58], np.argsort(-scores)[:58])
                        ),
                    }
                )
    return report


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps({"pid": os.getpid(), "peak_rss": peak_rss(), "vm_hwm": linux_hwm()}))
    else:
        out = Path("evidence/scan.json")
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(run(), indent=2) + "\n")
