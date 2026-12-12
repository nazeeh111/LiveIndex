"""Make an offline comparison page and readable tables from the validated scores."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

MIB = 1024**2
FIELDS = (
    "n",
    "recall",
    "hit",
    "mrr",
    "p95_ms",
    "p99_ms",
    "p50_ms",
    "max_ms",
    "uncontended_p95_ms",
    "uncontended_n",
    "uncontended_recall",
    "fixed_revision_p95_ms",
    "fixed_revision_n",
    "fixed_revision_recall",
    "edit_probe_p95_ms",
    "edit_probe_n",
    "edit_probe_recall",
    "visible_p95_ms",
    "commit_p95_ms",
    "maintenance_max_ms",
    "inclusive_steady",
    "inclusive_peak",
    "storage_steady",
    "rss_steady",
    "sampled_rss_peak",
    "sampled_pss_peak",
    "post_exec_vm_hwm",
    "cpu_s",
    "vectors",
    "logical_read",
    "logical_write",
    "read_bytes",
    "write_bytes",
    "energy_j",
)
CASES = {
    "interactive": (
        "40,960 sources · Cache and scheduling",
        "small",
        "low",
        "The 8 MiB default and 32 MiB “Both” combine a packed scan cache with up to 40 ms of reader priority. Baseline uses the whole budget for full vectors. Three seeds, portable encoder, code and documentation excerpts.",
    ),
    "pacing": (
        "256 sources · MiniLM call scheduling",
        "hybrid-1",
        "hybrid-32",
        "Human questions, three seeds. The trailing number is the maximum inputs per uninterrupted encoder call. Compare within each pair.",
    ),
    "questions": (
        "512 sources · Release defaults on questions",
        "release-hybrid",
        "hybrid",
        "Human questions, MiniLM, three seeds. The release modes use the 8 MiB split. Excluding edit contenders reverses the hybrid p95 comparison. Select the corresponding measure to see it.",
    ),
    "mixed": (
        "1,600 sources · Mixed text and identifiers",
        "live8",
        "live-rerank",
        "Replay 1, portable encoder, three seeds. Control adapters serialize updates and reads. LiveIndex pins a revision.",
    ),
    "neural": (
        "512 sources · MiniLM and changing hot sets",
        "live8",
        "live-rerank",
        "Replay 1, MiniLM, three seeds. The cache controls vary full-vector retention and recomputation. Seeds are paired by runner.",
    ),
    "scale": (
        "100,000 sources · Scale probe",
        "live8",
        "faiss-sq8",
        "One descriptive seed with 92 excerpt requests and eight questions. The single LiveIndex maintenance event was compaction.",
    ),
    "shipping-scale": (
        "100,000 sources · Release check",
        "release-semantic",
        "release-hybrid",
        "The two release modes and 16 earlier configurations share one runner and the already observed scale trace. This check is descriptive.",
    ),
    "shipping-mixed": (
        "1,600 sources · Release check",
        "release-semantic",
        "release-hybrid",
        "A descriptive run of all 18 configurations on the first original mixed seed. No fresh performance decision.",
    ),
    "shipping-neural": (
        "512 sources · Release check",
        "release-semantic",
        "release-hybrid",
        "A descriptive run of all 18 configurations on the first original MiniLM seed. No fresh performance decision.",
    ),
    "mac-mixed": (
        "1,600 sources · Mac energy probe",
        "live8",
        "live-rerank",
        "One local Mac seed with competing work. The process energy counter is an OS estimate in joules. Compare only within this workload.",
    ),
    "mac-neural": (
        "512 sources · Apple sentence model",
        "live8",
        "live-rerank",
        "One macOS runner, Apple sentence model. Shared model storage is unknown. This machine is separate from the local Mac energy probe.",
    ),
}


def display(value, unit=1):
    if value is None:
        return "—"
    return f"{value / unit:,.2f}"


def markdown(title, case, note):
    scores = case["scores"]
    one = next(iter(scores.values()))
    text = [
        "## " + title,
        "",
        note,
        "",
        f"{one['n']:,} queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.",
        "",
        "| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, s in scores.items():
        timings = " | ".join(
            display(s[k]) for k in ("p50_ms", "p95_ms", "p99_ms", "max_ms", "visible_p95_ms")
        )
        text.append(
            f"| `{key}` | {s['recall']:.3%} | {s['targets']} | {s['mrr']:.4f} | {timings} |"
        )
    text.extend(
        [
            "",
            "| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for key, s in scores.items():
        storage = " | ".join(
            display(s[k], MIB) for k in ("inclusive_steady", "inclusive_peak", "rss_steady")
        )
        text.append(
            f"| `{key}` | {s['vectors']:,} | {display(s['cpu_s'])} | {s['rebuilds']} | {display(s['maintenance_max_ms'])} | {storage} | {display(s['energy_j'])} |"
        )
    if case["gates"]:
        text.extend(
            [
                "",
                "| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |",
                "| --- | ---: | ---: | ---: | --- |",
            ]
        )
        for key, gate in case["gates"].items():
            ratios = gate["ratios"]
            decision = "Pass" if gate["latency_pass"] else "Fail · " + ", ".join(gate["failed"])
            text.append(
                f"| `{key}` | {ratios['p95_ms']:.3f} | {ratios['p99_ms']:.3f} | {ratios['visible_p95_ms']:.3f} | {decision} |"
            )
            if "compute_pass" in gate:
                text.append(
                    f"| LEANN encoder work | | | | {'Pass' if gate['compute_pass'] else 'Fail'} · {ratios['vectors']:.3f} of control |"
                )
    text.append("")
    return text


def supplements(directory):
    """Keep resource probes separate. Even the quality columns refer to the same run."""
    page = {}
    metrics = {
        "n": "n",
        "recall": "recall",
        "hit": "hit",
        "sampled_rss_peak": "sampled_peak_rss",
        "rss_steady": "end_rss",
        "sampled_pss_peak": "sampled_peak_pss",
        "end_pss": "end_pss",
        "post_exec_vm_hwm": "post_exec_vm_hwm",
        "after_build_rss": "after_build_rss",
        "baseline_rss": "baseline_rss",
        "cache_steady": "cache_payload_end",
        "inclusive_peak": "peak_disk",
        "inclusive_steady": "end_disk",
    }
    with (directory / "memory.csv").open(newline="") as stream:
        memory = list(csv.DictReader(stream))
    for suite, title in (
        ("scale", "100,000 sources · Linux memory"),
        ("mixed", "1,600 sources · Linux memory"),
        ("neural", "512 sources · MiniLM memory"),
    ):
        trials = [r for r in memory if r["suite"] == suite]
        rows = {r["engine"]: {k: float(r[v]) for k, v in metrics.items()} for r in trials}
        gap = max(float(r["max_gap_ms"]) for r in trials)
        assert len(rows) == len(trials) == 16 and len({r["trace"] for r in trials}) == 1
        page["memory-" + suite] = {
            "title": title,
            "a": "live8",
            "b": "live-retain",
            "note": (
                f"Separate memory run, seed {trials[0]['seed']}. "
                f"Maximum sampling gap {gap:.1f} ms. The baseline includes the parsed trace."
            ),
            "initial": "sampled_rss_peak",
            "rows": rows,
        }
    keys = (
        "n",
        "hit",
        "recall",
        "energy_j",
        "replay_energy_j",
        "cpu_s",
        "vectors",
        "cache_steady",
        "scan_cache_steady",
        "storage_steady",
        "rss_steady",
    )
    with (directory / "energy.csv").open(newline="") as stream:
        probes = list(csv.DictReader(stream))
    rows = {r["engine"]: {k: float(r[k]) for k in keys} for r in probes}
    assert len(rows) == len(probes) == 6 and len({r["stream"] for r in probes}) == 1
    page["energy"] = {
        "title": "Apple sentence model · Process energy",
        "a": "live-retain",
        "b": "live-recompute",
        "initial": "energy_j",
        "note": (
            "Local Mac development trace. These are OS process estimates with other work "
            "running. Shared Apple model storage is unknown. No claim about total machine energy."
        ),
        "rows": rows,
    }
    return page


def generate(cases, output):
    page = {}
    table = [
        "# LiveIndex scorecards",
        "",
        "[Interpretation and reproduction](../evaluation.md) · [Per-seed results](replay/per-seed.csv) · [Memory supplement](memory.csv) · [Energy probe](energy.csv)",
        "",
        "Nearest-rank request percentiles include contention probes. Verified edit time ends when a reader has checked all changed keys. Target counts use one annotated current source per request. Recall compares the returned set with exact cosine neighbors at the observed revision. MRR is mean reciprocal rank of that source.",
        "",
        "Totals include setup, build, queries, writes and maintenance. Resource footprints use maxima across the listed seeds. Disk peaks are lower bounds from samples. End RSS includes the runtime, live index, source trace and caches. The separate memory supplement has corrected peak measurements. No wall-power measurement is available.",
        "",
        "Each latency decision uses the unrounded values and all quality and timing conditions. Failed decisions name the missed conditions. Encoder work has its own decision only for the LEANN cache comparison. See the [frozen thresholds](../../benchmarks/frozen.json).",
        "",
    ]
    for name, (title, a, b, note) in CASES.items():
        if name not in cases:
            continue
        case = cases[name]
        rows = {key: {f: s.get(f) for f in FIELDS} for key, s in case["scores"].items()}
        assert a in rows and b in rows and len({row["n"] for row in rows.values()}) == 1
        page[name] = {"title": title, "a": a, "b": b, "note": note, "rows": rows}
        table.extend(markdown(title, case, note))
    page.update(supplements(output))
    raw = json.dumps(page, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("compare.html").read_text()
    (output / "explorer.html").write_text(template.replace("__LIVEINDEX_DATA__", raw))
    (output / "scorecards.md").write_text("\n".join(table).rstrip() + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("docs/results"))
    args = parser.parse_args()
    cases = json.loads((args.root / "replay/scores.json").read_text())
    cases.update(json.loads((args.root / "questions/scores.json").read_text()))
    cases.update(json.loads((args.root / "pacing/scores.json").read_text()))
    cases["interactive"] = json.loads((args.root / "interactive/scores.json").read_text())
    shipping = json.loads((args.root / "shipping/scores.json").read_text())
    cases.update({"shipping-" + suite: data for suite, data in shipping.items()})
    assert set(CASES) == set(cases)
    generate(cases, args.root)
