"""Development-only MiniLM call lengths, throughput and packed-code consistency."""

from __future__ import annotations

import json
import random
import tempfile
import time
from pathlib import Path

import numpy as np

from liveindex import Index, Source
from liveindex.encoders import normalized
from liveindex.minilm import MiniLM
from liveindex.vectors import Codec

from .profile import environment, paragraphs
from .streams import sha


def measure():
    model = MiniLM(".work/model")
    texts = [r["context"] for r in paragraphs("train") if 100 <= len(r["context"]) <= 1000][:96]
    reference = normalized(model, texts)
    codecs = {bits: Codec(model.dimensions, bits) for bits in (4, 8)}
    codes = {bits: codec.pack(reference) for bits, codec in codecs.items()}
    probes = []
    for round_no in (1, 2, 3):
        batches = [1, 2, 4, 8, 16, 32]
        random.Random(1123 + round_no).shuffle(batches)
        for size in batches:
            output = []
            elapsed = []
            start = time.process_time()
            for i in range(0, len(texts), size):
                begin = time.perf_counter()
                output.append(normalized(model, texts[i : i + size]))
                elapsed.append(1000 * (time.perf_counter() - begin))
            cpu = time.process_time() - start
            rows = np.vstack(output)
            mismatch = {}
            for bits, codec in codecs.items():
                packed = codec.pack(rows)
                mismatch[str(bits)] = int(
                    np.any(packed["code"] != codes[bits]["code"], axis=1).sum()
                )
            probes.append(
                {
                    "round": round_no,
                    "batch": size,
                    "call_ms": elapsed,
                    "cpu_s": cpu,
                    "max_abs_error": float(np.abs(reference - rows).max()),
                    "different_quantized_rows": mismatch,
                }
            )
    checks = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for bits in (4, 8):
            db = Index(Path(tmp) / f"test{bits}.db", encoder=model, bits=bits)
            db.apply([Source.text(str(i), text) for i, text in enumerate(texts)])
            for stage in ("build", "replace", "rebuild"):
                if stage == "replace":
                    db.apply(
                        [Source.text(str(i), texts[(i + 7) % len(texts)]) for i in range(0, 96, 7)],
                        delete=[str(i) for i in range(3, 96, 21)],
                    )
                if stage == "rebuild":
                    db.rebuild()
                try:
                    db.check(deep=True)
                except RuntimeError as error:
                    checks.append({"stage": stage, "bits": bits, "error": str(error)})
                else:
                    checks.append({"stage": stage, "bits": bits, "verified": True})
    return {
        "environment": environment(),
        "model": model.fingerprint,
        "input_digests": [sha(t) for t in texts],
        "probes": probes,
        "checks": checks,
    }


if __name__ == "__main__":
    out = Path("evidence/batches.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(measure(), indent=2) + "\n")
