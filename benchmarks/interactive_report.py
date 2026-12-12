"""Re-score the two fixed payload budgets without pooling them with replay 1."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict
from pathlib import Path

from .interactive import DEV, EVAL, MIB, OPTIONS, SEEDS, stream
from .replay import load
from .report import compare, summary, validate
from .streams import manifest


def measurements(trials):
    base = summary(trials)
    scans = [t[-1]["stats"]["scan_cache"] for t in trials]
    usage = [t[-1]["usage"] for t in trials]
    snapshots = [row["stats"] for trial in trials for row in trial if "stats" in row]
    return base | {
        "full_budget": snapshots[0]["cache"]["budget_bytes"],
        "packed_budget": snapshots[0]["scan_cache"]["budget_bytes"],
        "read_grace_ms": snapshots[0]["read_grace_ms"],
        "packed_peak_observed": max(s["scan_cache"]["payload_bytes"] for s in snapshots),
        "payload_peak_observed": max(
            s["scan_cache"]["payload_bytes"] + s["cache"]["payload_bytes"] for s in snapshots
        ),
        "packed_hits": sum(s["hits"] for s in scans),
        "packed_misses": sum(s["misses"] for s in scans),
        "packed_reused_bytes": sum(s["reused_bytes"] for s in scans),
        "sampled_rss_peak": max(
            m["memory_peak"].get("smaps_rss", m["memory_peak"]["rss"]) for m in usage
        ),
        "post_exec_vm_hwm": max(m["memory_peak"].get("vm_hwm", 0) for m in usage) or None,
    }


def check(root, output, *, dev=False, reconstruct=False):
    suite, seeds, size = ("development", SEEDS[:1], DEV) if dev else ("interactive", SEEDS, EVAL)
    records = []
    trials = {arm: [] for arm in OPTIONS}
    for seed in seeds:
        prefix = f"{suite}-portable-{seed}"
        (trace,) = load(root / f"{prefix}-manifest.jsonl.gz")
        assert (trace["suite"], trace["seed"], trace["size"]) == (suite, seed, asdict(size))
        assert len({doc["query_sha256"] for doc in trace["documents"]}) == len(trace["documents"])
        corpus = stream(seed, dev) if reconstruct else None
        if reconstruct:
            assert manifest(corpus) == trace
        truth = load(root / f"{prefix}-oracle.jsonl.gz")
        machine = None
        for arm, (full, packed, grace) in OPTIONS.items():
            rows = load(root / f"{prefix}-{arm}.jsonl.gz")
            validate(trace, truth, rows, arm, corpus=corpus)
            last = rows[-1]
            if not machine:
                machine = last["host"]
            assert machine == last["host"]
            for row in rows:
                if "stats" in row:
                    s = row["stats"]
                    assert s["cache"]["budget_bytes"] == full * MIB
                    assert s["scan_cache"]["budget_bytes"] == packed * MIB
                    assert s["read_grace_ms"] == grace
                    assert 0 <= s["scan_cache"]["payload_bytes"] <= packed * MIB
            assert last["stats"]["rebuilds"] == size.rounds // (size.maintain_period * 2)
            trials[arm].append(rows)
            records.append(
                {
                    "seed": seed,
                    "engine": arm,
                    "trace": trace["sha256"],
                    "cpu": machine["cpu"],
                    "commit": last["environment"]["sha"],
                    "run": last["environment"]["run"],
                    **measurements([rows]),
                }
            )
    scores = {arm: measurements(rows) for arm, rows in trials.items()}
    gates = {}
    if not dev:
        for first, second in [
            ("combined", "stream"),
            ("small", "low"),
            ("prefix", "stream"),
            ("grace", "stream"),
        ]:
            assert sum(OPTIONS[first][:2]) == sum(OPTIONS[second][:2])
            pairs = [
                (summary([a]), summary([b]))
                for a, b in zip(trials[first], trials[second], strict=True)
            ]
            gate = compare(scores[first], scores[second], pairs)
            gates[first + "/" + second] = gate
    output.mkdir(parents=True, exist_ok=True)
    with (output / "per-seed.csv").open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    result = {"suite": suite, "scores": scores, "gates": gates}
    (output / "scores.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--reconstruct", action="store_true")
    args = parser.parse_args()
    result = check(args.root, args.output, dev=args.dev, reconstruct=args.reconstruct)
    for system, s in result["scores"].items():
        print(system, s["n"], "requests", s["invalid"], "invalid or missing slots")
    for pair, gate in result["gates"].items():
        print(pair, "pass" if gate["latency_pass"] else "failed " + ", ".join(gate["failed"]))
