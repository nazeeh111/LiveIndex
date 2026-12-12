"""Development-only probe of released graph policies. No held-out queries."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from liveindex import Portable
from liveindex.encoders import normalized

SQUAD = "eee5fdbf62f8613a7812b03419e6b29617b74fd1"
HASH = {
    "train": "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955",
    "dev": "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9",
}


def paragraphs(split):
    path = Path(f".work/squad/dataset/{split}-v1.1.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fLsS",
                "--retry",
                "3",
                f"https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/{SQUAD}/dataset/{path.name}",
                "-o",
                str(path),
            ],
            check=True,
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASH[split]:
        raise RuntimeError("SQuAD checksum mismatch")
    return [p for article in json.loads(path.read_text())["data"] for p in article["paragraphs"]]


def environment():
    return {
        "sha": os.environ.get("GITHUB_SHA")
        or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "run": os.environ.get("GITHUB_RUN_ID"),
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "arch": platform.machine(),
        "sqlite": sqlite3.sqlite_version,
        "packages": {
            d.metadata["Name"]: d.version
            for d in importlib.metadata.distributions()
            if d.metadata["Name"].lower()
            in {
                "numpy",
                "msgpack",
                "psutil",
                "pyzmq",
                "faiss-cpu",
                "hnswlib",
                "onnxruntime",
                "tokenizers",
                "leann-core",
                "leann-backend-hnsw",
            }
        },
    }


def main():
    from liveindex.leann import BoundedEmbeddings, Graph

    base = Path(".work/profile")
    base.mkdir(exist_ok=True, parents=True)
    out = Path("evidence/profile.json")
    out.parent.mkdir(exist_ok=True)
    encoder = Portable()
    corpus = paragraphs("train")[:512]
    texts = [p["context"] for p in corpus]
    keys = [str(i) for i in range(len(texts))]
    queries = [p["qas"][0]["question"] for p in corpus[:6]]
    report = {
        "environment": environment(),
        "rows": len(texts),
        "policies": {},
        "encoder": encoder.fingerprint,
    }
    start = time.perf_counter()
    data = normalized(encoder, texts)
    report["encoding_s"] = time.perf_counter() - start
    vectors = normalized(encoder, queries)
    for policy in ("stored", "compact", "pruned", "compact-adaptive"):
        path = base / policy
        path.mkdir(exist_ok=True)
        seen = []

        def compute(ids, seen=seen):
            seen.extend(ids)
            return normalized(encoder, [texts[i] for i in ids])

        start = time.perf_counter()
        cache = BoundedEmbeddings(encoder, 256 * encoder.dimensions * 4)
        cached = cache.bind(1, texts)

        def reuse(ids, seen=seen, cached=cached):
            seen.extend(ids)
            return cached(ids)

        graph = Graph(
            path,
            data,
            keys,
            policy.split("-")[0],
            reuse if policy.endswith("adaptive") else compute,
        )
        profile = {
            "build_ms": (time.perf_counter() - start) * 1e3,
            "bytes": sum(p.stat().st_size for p in path.iterdir()),
            "searches": [],
        }
        report["policies"][policy] = profile
        for j in list(range(6)) * 2:
            seen.clear()
            truth = set(np.argsort(-(data @ vectors[j]))[:10].tolist())
            start = time.perf_counter()
            found = graph.search(vectors[j], 10)
            ms = (time.perf_counter() - start) * 1e3
            profile["searches"].append(
                {
                    "query": j,
                    "ms": ms,
                    "nodes": len(seen),
                    "unique": len(set(seen)),
                    "ids": [key for key, _ in found],
                    "recall": len(truth & {int(key) for key, _ in found}) / 10,
                }
            )
        graph.close()
        profile["cache"] = cache.cache.stats()
        out.write_text(json.dumps(report, indent=2) + "\n")
        print(policy, json.dumps(profile), flush=True)
        if policy != "stored":
            assert sum(s["nodes"] for s in profile["searches"]) > 0


if __name__ == "__main__":
    main()
