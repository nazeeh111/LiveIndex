"""Rebuild every embedding and independently check each archived top ten.

The replay oracle scores all editions then filters a set of live IDs. This verifier
walks a key-to-edition map, multiplies only live rows in blocks in float64 and
orders by score and immutable edition ID. It records numerical ties explicitly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from liveindex.encoders import normalized

from .engines import encoder
from .profile import environment
from .replay import load
from .streams import make, manifest


def verify(directory: Path, suite: str, seed: int, model_name: str):
    name = f"{suite}-{model_name}-{seed}"
    if suite == "interactive":
        from .interactive import stream

        data = stream(seed)
    else:
        data = make(suite, seed)
    assert load(directory / f"{name}-manifest.jsonl.gz") == [manifest(data)]
    answers = load(directory / f"{name}-oracle.jsonl.gz")
    meta = answers.pop()
    model = encoder(model_name)
    assert meta["trace"] == data["sha256"] and meta["model"] == model.fingerprint
    docs = data["documents"]
    matrix = np.empty((len(docs), model.dimensions), np.float32)
    assert list(matrix.shape) == meta["shape"]
    for i in range(0, len(docs), 32):
        matrix[i : i + 32] = normalized(model, [d["text"] for d in docs[i : i + 32]])
    norm_error = float(np.max(np.abs(np.linalg.norm(matrix, axis=1) - 1)))
    assert norm_error < 2e-6
    states = {1: dict(enumerate(range(data["size"]["initial"])))}
    for rev, step in enumerate(data["rounds"], 2):
        after = states[rev - 1].copy()
        for key in step["delete"]:
            del after[key]
        after.update(step["put"])
        states[rev] = after
    requests = set()
    max_error = max_order_error = 0.0
    changed_sets = changed_orders = 0
    for answer in answers:
        epoch, offset, revision = answer["epoch"], answer["index"], answer["revision"]
        assert (epoch, offset, revision) not in requests
        requests.add((epoch, offset, revision))
        request = data["rounds"][epoch - 2]["queries"][offset]
        state = states[revision]
        assert state[request["key"]] == request["target"]
        question = docs[request["target"]]["query"]
        q = normalized(model, [question])[0].astype(np.float64)
        assert abs(np.linalg.norm(q) - 1) < 2e-6
        live = np.fromiter(state.values(), dtype=np.int64)
        values = np.full(len(matrix), -np.inf)
        for i in range(0, len(live), 2048):
            ids = live[i : i + 2048]
            values[ids] = matrix[ids].astype(np.float64) @ q
        best = live[np.lexsort((live, -values[live]))[:10]]
        recorded = answer["top"]
        assert len(set(recorded)) == len(recorded) == 10
        assert np.isfinite(values[recorded]).all()
        max_error = max(max_error, float(np.max(np.abs(values[recorded] - answer["scores"]))))
        max_order_error = max(
            max_order_error, float(np.max(np.abs(values[best] - values[recorded])))
        )
        changed_orders += int(best.tolist() != recorded)
        changed_sets += int(set(best) != set(recorded))
    expected = set()
    for epoch, step in enumerate(data["rounds"], 2):
        expected.add((epoch, 0, epoch - 1))
        expected.add((epoch, 1, epoch - 1))
        expected.update((epoch, i, epoch) for i in range(1, len(step["queries"])))
    assert expected == requests
    return {
        "stream": data["sha256"],
        "suite": suite,
        "seed": seed,
        "model": model.fingerprint,
        "documents": len(docs),
        "rankings": len(answers),
        "max_norm_error": norm_error,
        "max_score_error": max_error,
        "max_rank_score_difference": max_order_error,
        "different_orders": changed_orders,
        "different_sets": changed_sets,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []
    for root in args.directories:
        for path in sorted(root.rglob("*-manifest.jsonl.gz")):
            suite, model, seed = path.name.removesuffix("-manifest.jsonl.gz").split("-")
            result = verify(path.parent, suite, int(seed), model)
            checks.append(result)
            print(json.dumps(result), flush=True)
    if not checks:
        raise ValueError("No oracle files")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({"environment": environment(), "checks": checks}, indent=2) + "\n"
    )
