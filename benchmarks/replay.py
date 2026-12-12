"""Run in a fresh interpreter per engine. Exact answers are scored in a separate process."""

from __future__ import annotations

import argparse
import gc
import gzip
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from liveindex.encoders import normalized

from .engines import CONTROLS, LIVE, Control, Counted, K, Live, encoder
from .profile import environment
from .resources import Meter, change, counters, host
from .streams import SIZES, encoded, make, manifest, sha

clock = time.perf_counter
PACING = {
    "semantic-1": ("live8", 1),
    "semantic-32": ("live8", 32),
    "hybrid-1": ("live-hybrid", 1),
    "hybrid-32": ("live-hybrid", 32),
    "retain-1": ("live-retain", 1),
    "retain-32": ("live-retain", 32),
}
RELEASE = {"release-semantic": "live8", "release-hybrid": "live-hybrid"}


def dump(path, rows):
    with gzip.open(path, "wt", encoding="utf-8") as out:
        for item in rows:
            out.write(encoded(item) + "\n")


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as src:
        return [json.loads(line) for line in src]


def model_size(name):
    if name == "apple":
        return None
    if name == "minilm":
        return sum(p.stat().st_size for p in Path(".work/model").iterdir() if p.is_file())
    return 0


def oracle(trace, model_name, output):
    """Exhaustive normalized dot products over the precise active set. Never feeds an engine."""
    start = clock()
    before = counters()
    model = encoder(model_name)
    docs = trace["documents"]
    n = trace["size"]["initial"]
    matrix = np.empty((len(docs), model.dimensions), np.float32)
    for i in range(0, len(docs), 32):
        matrix[i : i + 32] = normalized(model, [d["text"] for d in docs[i : i + 32]])
    active = set(range(n))
    rows = []
    for epoch, step in enumerate(trace["rounds"], 2):
        if epoch == 2:
            keys = dict(enumerate(range(n)))
        previous = active.copy()
        for key in step["delete"]:
            active.remove(keys.pop(key))
        for key, rid in step["put"]:
            if key in keys:
                active.remove(keys[key])
            active.add(rid)
            keys[key] = rid
        assert len(active) == n
        for i, q in enumerate(step["queries"]):
            query = normalized(model, [docs[q["target"]]["query"]])[0]
            raw = np.einsum("ij,j->i", matrix, query, dtype=np.float64)
            for revision, live in ((epoch - 1, previous), (epoch, active)):
                if (i == 0 and revision == epoch) or (i >= 2 and revision < epoch):
                    continue
                ids = np.asarray(sorted(live), dtype=np.int64)
                best = ids[np.argsort(-raw[ids], kind="stable")[:K]]
                rows.append(
                    {
                        "epoch": epoch,
                        "index": i,
                        "revision": revision,
                        "top": best.tolist(),
                        "scores": raw[best].tolist(),
                    }
                )
    rows.append(
        {
            "oracle_s": clock() - start,
            "counter_delta": change(before, counters()),
            "trace": trace["sha256"],
            "model": model.fingerprint,
            "shape": list(matrix.shape),
        }
    )
    dump(output, rows)


class Session:
    def __init__(self, trace, root, name, model_name):
        self.trace = trace
        self.root = root
        self.name = name
        self.model_name = model_name
        self.docs = trace["documents"]
        self.n = trace["size"]["initial"]
        self.events = []
        self.meter = Meter(root, model_size(model_name))

    def query(self, epoch, i, request, release=None, intended=None):
        text = self.docs[request["target"]]["query"]
        begin = clock()
        intended = begin if intended is None else intended
        pinned = None

        def gate():
            nonlocal pinned
            pinned = clock()
            if release:
                release()

        revision, rows = self.engine.search(text, gate)
        end = clock()
        assert pinned is not None
        return {
            "type": "query",
            "epoch": epoch,
            "index": i,
            "revision": revision,
            "target": request["target"],
            "role": request["role"],
            "kind": self.docs[request["target"]]["kind"],
            "begin_s": begin - self.start,
            "latency_ms": 1000 * (end - intended),
            "service_ms": 1000 * (end - begin),
            "pin_wait_ms": 1000 * (pinned - begin),
            "arrival_slip_ms": 1000 * (begin - intended),
            "hits": [[key, digest, at, line, sha(body)] for key, digest, at, line, body in rows],
        }

    def compete(self, pool, epoch, step, index):
        # Start the writer/maintainer after the first query pins a read. A second
        # reader is due 5 ms after work starts, even when the first is still busy.
        pinned = threading.Event()
        started = threading.Event()
        origin = []

        def gate():
            pinned.set()
            if not started.wait(90):
                raise TimeoutError("No concurrent operation began")

        def work():
            if not pinned.wait(90):
                raise TimeoutError("No reader pinned")
            begin = clock()
            origin.append(begin)
            started.set()
            if index == 0:
                assert self.engine.edit(step["put"], step["delete"]) == epoch
                committed = clock()
                assert self.engine.visible(step["put"], step["delete"]) == epoch
                seen = clock()
                return {
                    "type": "edit",
                    "epoch": epoch,
                    "begin_s": begin - self.start,
                    "commit_ms": (committed - begin) * 1000,
                    "visible_ms": (seen - begin) * 1000,
                    "puts": len(step["put"]),
                    "deletes": len(step["delete"]),
                }
            action = self.engine.maintain()
            return {
                "type": "maintenance",
                "epoch": epoch,
                "begin_s": begin - self.start,
                "action": action,
                "ms": (clock() - begin) * 1000,
            }

        first = pool.submit(self.query, epoch, index, step["queries"][index], gate)
        job = pool.submit(work)
        if not started.wait(90):
            first.result(timeout=1)
            raise TimeoutError("No concurrent operation")
        intended = origin[0] + 0.005
        time.sleep(max(0, intended - clock()))
        second = self.query(epoch, index + 1, step["queries"][index + 1], intended=intended)
        self.events.extend([first.result(), second, job.result()])

    def open_engine(self, model):
        if self.name in PACING:
            variant, width = PACING[self.name]
            return Live(
                self.root,
                variant,
                model,
                self.docs,
                self.n,
                cache_bytes=4 * 1024**2,
                scan_cache_bytes=4 * 1024**2,
                read_grace_ms=40,
                encoder_batch_size=width,
            )
        if self.name in RELEASE:
            return Live(
                self.root, RELEASE[self.name], model, self.docs, self.n, release_defaults=True
            )
        engine_type = Live if self.name in LIVE else Control
        return engine_type(self.root, self.name, model, self.docs, self.n)

    def run(self, output):
        self.start = clock()
        self.meter.start()
        model = Counted(encoder(self.model_name))
        self.engine = self.open_engine(model)
        opened = clock()
        assert self.engine.edit([(k, k) for k in range(self.n)], []) == 1
        built = clock()
        self.meter.sample()
        self.events.append(
            {
                "type": "build",
                "model_open_ms": 1000 * (opened - self.start),
                "build_ms": 1000 * (built - opened),
                "stats": self.engine.stats(),
            }
        )
        workloads = counters()
        with ThreadPoolExecutor(max_workers=2) as pool:
            for epoch, step in enumerate(self.trace["rounds"], 2):
                before = counters()
                t = clock()
                self.compete(pool, epoch, step, 0)
                self.events.extend(self.query(epoch, i, step["queries"][i]) for i in (2, 3))
                offset = 4
                if step["maintenance"]:
                    self.compete(pool, epoch, step, 4)
                    offset = 6
                for i in range(offset, len(step["queries"])):
                    self.events.append(self.query(epoch, i, step["queries"][i]))
                size, alloc = self.meter.sample()
                self.events.append(
                    {
                        "type": "epoch",
                        "epoch": epoch,
                        "duration_ms": (clock() - t) * 1000,
                        "counters": change(before, counters()),
                        "storage": size,
                        "allocated": alloc,
                        "stats": self.engine.stats(),
                    }
                )
        replay = change(workloads, counters())
        gc.collect()
        stats = self.engine.stats()
        usage = self.meter.finish()
        self.engine.close()
        self.events.append(
            {
                "type": "run",
                "engine": self.name,
                "trace": self.trace["sha256"],
                "suite": self.trace["suite"],
                "seed": self.trace["seed"],
                "model": model.fingerprint,
                "calls": model.calls,
                "vectors": model.rows,
                "usage": usage,
                "replay_counters": replay,
                "stats": stats,
                "host": host(),
                "environment": environment(),
            }
        )
        dump(output, self.events)


def score(trace, oracle_rows, events):
    """Join observed hit identities with independent source history and exhaustive top-k."""
    assert trace["sha256"] == events[-1]["trace"] == oracle_rows[-1]["trace"]
    assert events[-1]["model"] == oracle_rows[-1]["model"]
    truths = {(r["epoch"], r["index"], r["revision"]): r["top"] for r in oracle_rows[:-1]}
    docs = trace["documents"]
    active = {i: (i, 1) for i in range(trace["size"]["initial"])}
    by_q = {(r["epoch"], r["index"]): r for r in events if r["type"] == "query"}
    assert len(by_q) == trace["size"]["per_round"] * len(trace["rounds"])
    for epoch, step in enumerate(trace["rounds"], 2):
        previous = active.copy()
        for k in step["delete"]:
            del active[k]
        for k, rid in step["put"]:
            active[k] = (rid, epoch)
        for i, q in enumerate(step["queries"]):
            row = by_q[epoch, i]
            assert row["target"] == q["target"]
            rev = row["revision"]
            top = truths[epoch, i, rev]
            state = active if rev == epoch else previous
            assert state[q["key"]][0] == q["target"]
            found = []
            stale = 0
            for key, digest, at, line, body_hash in row["hits"]:
                rid, stamp = state.get(key, (-1, 0))
                doc = docs[rid]
                valid = (
                    rid >= 0
                    and stamp == at
                    and body_hash == digest == doc["digest"]
                    and doc["line"] <= line <= doc["line"] + doc["text"].count("\n")
                    and rid not in found
                )
                stale += int(not valid)
                found.append(rid if valid else -1)
            assert len(found) <= K
            row.update(
                stale=stale,
                missing=K - len(found),
                observed=found,
                truth=top,
                recall=len(set(found) & set(top)) / K,
                success=int(q["target"] in found),
                reciprocal_rank=1 / (1 + found.index(q["target"])) if q["target"] in found else 0.0,
            )
    return events


def launch(suite, seed, model, names, output, *, source=None):
    label = f"{suite}-{model}-{seed}"
    work = Path(".work/replays")
    work.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix=label + "-", dir=work))
    output.mkdir(parents=True, exist_ok=True)
    trace = json.loads(Path(source).read_text()) if source else make(suite, seed)
    assert trace["suite"] == suite and trace["seed"] == seed
    assert trace["sha256"] == sha(encoded({k: v for k, v in trace.items() if k != "sha256"}))
    path = base / "stream.json"
    path.write_text(encoded(trace))
    manifest_path = output / f"{label}-manifest.jsonl.gz"
    if manifest_path.exists():
        raise FileExistsError(f"Choose a new --output directory. Already measured {label}")
    dump(manifest_path, [manifest(trace)])
    systems = names.copy()
    random.Random(seed).shuffle(systems)
    order = ["oracle", *systems]
    for name in order:
        print(f"{label}: {name}", flush=True)
        root = base / name
        root.mkdir(exist_ok=False)
        out = output / f"{label}-{name}.jsonl.gz"
        if out.exists():
            raise FileExistsError(f"Choose a new --output directory. Already measured {out}")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "benchmarks.replay",
                "--child",
                name,
                "--source",
                str(path),
                "--root",
                str(root),
                "--output",
                str(out),
                "--model",
                model,
            ],
            check=False,
            env={**os.environ, "TMPDIR": str(root.resolve())},
        )
        if proc.returncode:
            raise RuntimeError(f"{label} failed for {name} with status {proc.returncode}")
        if name == "oracle":
            truth = load(out)
        else:
            measured = score(trace, truth, load(out))
            dump(out, measured)
            print(
                "complete", name, "wall s", round(measured[-1]["usage"]["elapsed_s"], 1), flush=True
            )


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=SIZES, default="smoke")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--model", choices=["minilm", "portable", "apple"], default="portable")
    ap.add_argument("--engines", nargs="+", choices=[*LIVE, *CONTROLS, *RELEASE, *PACING])
    ap.add_argument("--source", type=Path)
    ap.add_argument("--output", type=Path, default=Path("evidence"))
    ap.add_argument("--root", type=Path)
    ap.add_argument("--child", choices=[*LIVE, *CONTROLS, *RELEASE, *PACING, "oracle"])
    args = ap.parse_args()
    if args.child:
        trace = json.loads(args.source.read_text())
        if args.child == "oracle":
            oracle(trace, args.model, args.output)
        else:
            Session(trace, args.root, args.child, args.model).run(args.output)
        return
    default = [*LIVE, *CONTROLS]
    if args.suite in {"questions", "pacing"}:
        if args.model != "minilm":
            ap.error("The question-only suite requires --model minilm")
        default = list(PACING) if args.suite == "pacing" else [*RELEASE, *default]
    launch(
        args.suite, args.seed, args.model, args.engines or default, args.output, source=args.source
    )


if __name__ == "__main__":
    main()
