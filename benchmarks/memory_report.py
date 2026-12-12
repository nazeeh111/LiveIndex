"""Check the separate Linux memory experiment. Do not use its timings for decisions."""

from __future__ import annotations

import argparse
import csv
from itertools import pairwise
from pathlib import Path

from .replay import load
from .report import RULES, summary, validate
from .streams import make, manifest

BASE = "ba754654ab4288fa4c4e1ad64e16ef02da419528"
HISTORICAL = ("48942736652", "4f2b54ef2a5efe558fca0d4ef95fc7b6d3b4211c")


def engine_revision(usage, environment):
    """The first run recorded the meter commit. Its workflow pinned the engine separately."""
    commit = usage.get("engine_commit")
    if (str(environment["run"]), environment["sha"]) == HISTORICAL:
        if commit and commit != BASE:
            raise ValueError("Conflicting engine commit for the memory supplement")
        return BASE, "workflow .github/workflows/measure.yml lines 37–43 and 99–103"
    return (commit, "run metadata") if commit else (None, "unrecorded")


def rows(root, *, reconstruct=False):
    """One paired seed per workload, every system, with no host or trace mixing."""
    for suite, settings in RULES["suites"].items():
        seed = settings["seeds"][0]
        prefix = f"{suite}-{settings['model']}-{seed}"
        (trace,) = load(root / f"{prefix}-manifest.jsonl.gz")
        assert trace["suite"] == suite and trace["seed"] == seed
        ref = load(root / f"{prefix}-oracle.jsonl.gz")
        corpus = make(suite, seed) if reconstruct else None
        if corpus:
            assert manifest(corpus) == trace
        environment = machine = None
        for name in RULES["live"] + RULES["controls"]:
            trial = load(root / f"{prefix}-{name}.jsonl.gz")
            validate(trace, ref, trial, name, corpus=corpus)
            scores = summary([trial])
            assert scores["invalid"] == 0
            result = trial[-1]
            if environment is None:
                environment, machine = result["environment"], result["host"]
            assert (environment, machine) == (result["environment"], result["host"])
            assert environment["platform"] == "Linux"
            data = result["usage"]
            engine, origin = engine_revision(data, environment)
            points = data["memory_phases"]
            peak = data["memory_peak"]
            assert len(points) == settings["rounds"] + 3
            assert data["file_samples"] >= len(points) - 1
            assert all(a["elapsed_s"] <= b["elapsed_s"] for a, b in pairwise(points))
            for field in ["vm_hwm", "smaps_rss", "pss", "rss"]:
                assert peak[field] >= max(point[field] for point in points) > 0
            assert data["inclusive_peak"] == data["storage_peak"] + data["model_bytes"]
            assert data["inclusive_steady"] == data["storage_steady"] + data["model_bytes"]
            yield {
                "suite": suite,
                "seed": seed,
                "engine": name,
                **{k: scores[k] for k in ("n", "exact_slots", "targets", "recall", "hit")},
                "baseline_rss": points[0]["smaps_rss"],
                "baseline_vm_hwm": points[0]["vm_hwm"],
                "baseline_pss": points[0]["pss"],
                "after_build_rss": points[1]["smaps_rss"],
                "end_rss": points[-1]["smaps_rss"],
                "sampled_peak_rss": peak["smaps_rss"],
                "post_exec_vm_hwm": peak["vm_hwm"],
                "sampled_peak_pss": peak["pss"],
                "end_pss": points[-1]["pss"],
                "lifetime_ru_maxrss": data["rss_peak"],
                "model_bytes": data["model_bytes"],
                "cache_payload_end": result["stats"]["cache"].get("payload_bytes", 0),
                "peak_disk": data["inclusive_peak"],
                "end_disk": data["inclusive_steady"],
                "peak_allocated_excluding_model": data["allocated_peak"],
                "end_allocated_excluding_model": data["allocated_steady"],
                "open_deleted_peak": data["open_deleted_peak"],
                "max_gap_ms": data["largest_sample_gap_ms"],
                "samples": data["file_samples"],
                "cpu": machine["cpu"],
                "run": environment["run"],
                "engine_commit": engine,
                "engine_evidence": origin,
                "meter_commit": environment["sha"],
                "trace": result["trace"],
            }


def write(root, output, *, reconstruct=False):
    records = list(rows(root, reconstruct=reconstruct))
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print(f"Checked {len(records)} separate Linux memory runs")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reconstruct", action="store_true")
    args = parser.parse_args()
    write(args.root, args.output, reconstruct=args.reconstruct)
