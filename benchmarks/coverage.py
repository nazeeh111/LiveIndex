"""Check distinct prompts, overlapping source text and intentionally repeated trials."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from itertools import combinations
from pathlib import Path

PRIMARY = {
    "development/smoke": 1,
    "development/interactive": 1,
    "replay/mixed": 3,
    "replay/neural": 3,
    "replay/scale": 1,
    "interactive": 3,
    "questions": 3,
    "pacing": 3,
}


def inspect(directory, seeds, fingerprints):
    files = sorted(directory.glob("*-manifest.jsonl.gz"))
    if len(files) != seeds:
        raise ValueError(f"Expected {seeds} manifest(s) in {directory}")
    hashes = {"texts": set(), "candidate_prompts": set(), "issued_prompts": set()}
    requests = 0
    issued_by_kind = {}
    for path in files:
        raw = gzip.decompress(path.read_bytes())
        trace = json.loads(raw)
        key = trace["suite"], trace["seed"]
        if key in fingerprints:
            raise ValueError(f"Duplicate primary trace {key}")
        fingerprints[key] = hashlib.sha256(raw).digest()
        docs = trace["documents"]
        hashes["texts"].update(d["digest"] for d in docs)
        hashes["candidate_prompts"].update(d["query_sha256"] for d in docs)
        for step in trace["rounds"]:
            for query in step["queries"]:
                requests += 1
                doc = docs[query["target"]]
                hashes["issued_prompts"].add(doc["query_sha256"])
                issued_by_kind.setdefault(doc["kind"], set()).add(doc["query_sha256"])
    return requests, hashes, {key: len(values) for key, values in issued_by_kind.items()}


def rankings(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        rows = list(map(json.loads, stream))
    meta = rows.pop()
    keys = {(r["epoch"], r["index"], r["revision"]): r for r in rows}
    if not keys or len(keys) != len(rows):
        raise ValueError(f"Incomplete exact reference in {path}")
    return keys, (meta["trace"], meta["model"], meta["shape"])


def compare_references(left, right):
    a, source = rankings(left)
    b, other = rankings(right)
    if source != other or a.keys() != b.keys():
        raise ValueError("The repeated reference has a different trace, model or request list")
    return {
        "rankings": len(a),
        "different_sets": sum(set(a[k]["top"]) != set(b[k]["top"]) for k in a),
        "different_orders": sum(a[k]["top"] != b[k]["top"] for k in a),
        "max_score_difference_by_rank": max(
            abs(x - y) for k in a for x, y in zip(a[k]["scores"], b[k]["scores"], strict=True)
        ),
    }


def report(root):
    seen, streams, totals = {}, {}, {}
    for name, count in PRIMARY.items():
        requests, hashes, by_kind = inspect(root / name, count, seen)
        streams[name] = hashes
        totals[name] = {
            "requests": requests,
            "issued_by_kind": by_kind,
            **{k: len(v) for k, v in hashes.items()},
        }
    overlap = {}
    for i, j in combinations(streams, 2):
        counts = {k: len(v & streams[j][k]) for k, v in streams[i].items()}
        if any(counts.values()):
            overlap[f"{i} + {j}"] = counts
    repeats = {}
    groups = {
        "memory": 3,
        "shipping": 3,
        "replay/mac-mixed": 1,
        "replay/mac-neural": 1,
        "development/local-apple-reference": 1,
        "energy": 1,
    }
    for folder, n in groups.items():
        paths = sorted((root / folder).glob("*-manifest.jsonl.gz"))
        if len(paths) != n:
            raise ValueError(f"Expected {n} repeated traces in {folder}")
        for path in paths:
            prefix = path.name.removesuffix("-manifest.jsonl.gz")
            suite, model, seed = prefix.split("-")
            raw = gzip.decompress(path.read_bytes())
            if hashlib.sha256(raw).digest() != seen[suite, int(seed)]:
                raise ValueError(f"Input schedule or documents changed in {folder}/{prefix}")
            name = f"{folder}/{prefix}"
            if folder in {"energy", "replay/mac-neural"}:
                # This stream was also used with a different encoder.
                repeats[name] = {"same_manifest": True, "different_model": True}
                continue
            oracle = prefix + "-oracle.jsonl.gz"
            original = "replay/mac-neural" if model == "apple" else f"replay/{suite}"
            repeats[name] = {
                "same_manifest": True,
                **compare_references(root / original / oracle, path.with_name(oracle)),
            }
    return {"distinct": totals, "nonzero_intersections": overlap, "repeats": repeats}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path, help="Root of the extracted measurement archive")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    table = report(args.root)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(table, sort_keys=True, indent=2) + "\n")
