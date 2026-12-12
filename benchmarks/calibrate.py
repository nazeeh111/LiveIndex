"""Development-only cutoff experiment. Always uses the training split."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from liveindex import Portable
from liveindex.encoders import normalized
from liveindex.minilm import MiniLM
from liveindex.vectors import Codec

from .profile import environment, paragraphs


def calibrate():
    corpus = paragraphs("train")[:1600]
    encoder = Portable()
    docs = normalized(encoder, [p["context"] for p in corpus])
    queries = normalized(encoder, [p["qas"][0]["question"] for p in corpus[:200]])
    exact = queries @ docs.T
    order = np.argsort(-exact, axis=1, kind="stable")[:, :10]
    report = {"environment": environment(), "settings": []}
    for bits in [4, 8]:
        packed = Codec(384, bits).pack(docs)
        if bits == 8:
            codes = packed["code"].view(np.int8)
        else:
            codes = np.empty(docs.shape, dtype=np.int8)
            codes[:, ::2] = packed["code"] & 15
            codes[:, 1::2] = packed["code"] >> 4
            codes -= 8
        estimates = queries @ (codes * packed["scale"][:, None]).T
        cutoff = np.sort(estimates, axis=1)[:, [-10, -11]].mean(axis=1)
        for threshold in (0, 0.25, 0.5, 1, 2, 4, 8, 10):
            mask = np.abs(estimates - cutoff[:, None]) < threshold * packed["scale"]
            ranking = np.argsort(-np.where(mask, exact, estimates), axis=1, kind="stable")[:, :10]
            recall = [len(set(a) & set(b)) / 10 for a, b in zip(order, ranking, strict=True)]
            report["settings"].append(
                {
                    "bits": bits,
                    "threshold": threshold,
                    "recall": recall,
                    "reranks": mask.sum(axis=1).tolist(),
                }
            )
    return report


def neural():
    encoder = MiniLM(".work/model")
    corpus = paragraphs("train")[:256]
    start = time.perf_counter()
    docs = normalized(encoder, [p["context"] for p in corpus])
    cold = time.perf_counter() - start
    start = time.perf_counter()
    questions = normalized(encoder, [p["qas"][0]["question"] for p in corpus[:32]])
    codes = Codec(384, 8).pack(docs)
    estimates = questions @ (codes["code"].view(np.int8) * codes["scale"][:, None]).T
    scores = questions @ docs.T
    cutoff = np.sort(estimates, axis=1)[:, [-10, -11]].mean(axis=1)
    revisit = np.abs(estimates - cutoff[:, None]) <= 2 * codes["scale"]
    final = np.where(revisit, scores, estimates)
    return {
        "docs_s": cold,
        "query_and_rank_s": time.perf_counter() - start,
        "docs": len(docs),
        "queries": len(questions),
        "recall": [
            len(set(np.argsort(-a)[:10]) & set(np.argsort(-b)[:10])) / 10
            for a, b in zip(scores, final, strict=True)
        ],
        "reranks": revisit.sum(axis=1).tolist(),
        "first_query_top_ids": np.argsort(-scores[0])[:10].tolist(),
    }


if __name__ == "__main__":
    out = Path("evidence/calibration.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    data = calibrate()
    data["neural"] = neural()
    out.write_text(json.dumps(data, indent=2) + "\n")
