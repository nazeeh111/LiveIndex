"""Descriptive on-device energy check on the public, development-only smoke trace."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from .replay import launch, load
from .report import summary, validate
from .streams import make, manifest

STRATEGIES = [
    "live8",
    "live-recompute",
    "live-lru",
    "live-retain",
    "live-packed",
    "release-semantic",
]
TRACE = "39a277815397fba2a12e9b5507187f351d1b2f82f371b3519a6d74674d9fad54"


def report(root, path, *, reconstruct=False):
    prefix = "smoke-apple-7"
    (trace,) = load(root / f"{prefix}-manifest.jsonl.gz")
    assert trace["sha256"] == TRACE
    full = make("smoke", 7) if reconstruct else None
    if full:
        assert manifest(full) == trace
    answers = load(root / f"{prefix}-oracle.jsonl.gz")
    records = []
    for strategy in STRATEGIES:
        rows = load(root / f"{prefix}-{strategy}.jsonl.gz")
        validate(trace, answers, rows, strategy, corpus=full)
        last = rows[-1]
        assert last["environment"]["platform"] == "Darwin"
        base = summary([rows])
        assert base["invalid"] == 0
        records.append(
            {
                "engine": strategy,
                "model": last["model"],
                "commit": last["environment"]["sha"],
                "stream": TRACE,
                "cache_budget": last["stats"]["cache"]["budget_bytes"],
                "scan_budget": last["stats"]["scan_cache"]["budget_bytes"],
                **base,
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    for r in records:
        print(r["engine"], r["vectors"], "encoded rows", r["energy_j"], "process J")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path, help="Previously reconstructed smoke 7 trace")
    parser.add_argument("--report", type=Path, help="Validate existing records and write a table")
    parser.add_argument("--reconstruct", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.root, args.report, reconstruct=args.reconstruct)
    else:
        if sys.platform != "darwin":
            parser.error("Measure on macOS with the English sentence model")
        launch("smoke", 7, "apple", STRATEGIES, args.root, source=args.source)
