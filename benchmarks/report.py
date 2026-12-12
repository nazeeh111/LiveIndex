"""Offline raw-evidence validation and nearest-rank scorecards for the fixed protocol."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics as stats
from collections import Counter
from pathlib import Path

from .replay import load, score
from .streams import make, manifest

ROOT = Path(__file__).resolve().parent
RULES = json.loads((ROOT / "frozen.json").read_text())
K = RULES["k"]


def percentile(values, p):
    ordered = sorted(values)
    return ordered[math.ceil(p * len(ordered)) - 1]


def numbers(rows, key):
    return [row[key] for row in rows]


def workload(trace, ref):
    """Describe duplicate prompts and which legal snapshots actually differ."""
    docs = trace["documents"]
    active = {i: i for i in range(trace["size"]["initial"])}
    frequencies = Counter(docs[i]["query_sha256"] for i in active)
    truth = {(r["epoch"], r["index"], r["revision"]): r["top"] for r in ref[:-1]}
    queries = []
    ambiguous = switched = 0
    for epoch, step in enumerate(trace["rounds"], 2):
        for i, q in enumerate(step["queries"]):
            if i == 1:
                for key in step["delete"]:
                    frequencies[docs[active.pop(key)]["query_sha256"]] -= 1
                for key, rid in step["put"]:
                    if key in active:
                        frequencies[docs[active[key]]["query_sha256"]] -= 1
                    active[key] = rid
                    frequencies[docs[rid]["query_sha256"]] += 1
                switched += len(set(truth[epoch, 1, epoch - 1]) - set(truth[epoch, 1, epoch]))
            prompt = docs[q["target"]]["query_sha256"]
            queries.append(prompt)
            ambiguous += frequencies[prompt] > 1
    return {
        "requests": len(queries),
        "unique_prompts": len(set(queries)),
        "ambiguous_prompts": ambiguous,
        "changed_oracle_slots": switched,
    }


def validate(trace, ref, rows, system, *, corpus=None):
    """Reject missing, reordered, cross-model or inconsistent records. Never drop outliers."""
    last = rows[-1]
    assert last["engine"] == system and last["type"] == "run"
    assert last["trace"] == trace["sha256"] == ref[-1]["trace"]
    assert last["model"] == ref[-1]["model"]
    assert (last["suite"], last["seed"]) == (trace["suite"], trace["seed"])
    size = trace["size"]
    assert len(trace["rounds"]) == size["rounds"]
    docs = trace["documents"]
    assert len(docs) == size["initial"] + size["rounds"] * size["churn"] * 2
    assert len(ref) == size["rounds"] * (1 + size["per_round"]) + 1
    assert ref[-1]["shape"][0] == len(docs)
    for answer in ref[:-1]:
        values = answer["scores"]
        assert len(values) == K and all(math.isfinite(value) for value in values)
        assert sorted(zip(values, answer["top"], strict=True), key=lambda p: (-p[0], p[1])) == list(
            zip(values, answer["top"], strict=True)
        )
    truth = {(r["epoch"], r["index"], r["revision"]): r["top"] for r in ref[:-1]}
    assert len(truth) == len(ref) - 1
    queries = [r for r in rows if r["type"] == "query"]
    expected = [
        (epoch, i) for epoch in range(2, len(trace["rounds"]) + 2) for i in range(size["per_round"])
    ]
    assert [(r["epoch"], r["index"]) for r in queries] == expected
    assert len([r for r in rows if r["type"] == "build"]) == 1
    expected_epochs = list(range(2, 2 + size["rounds"]))
    for kind in ["epoch", "edit", "maintenance"]:
        required = (
            expected_epochs
            if kind != "maintenance"
            else [i for i in expected_epochs if trace["rounds"][i - 2]["maintenance"]]
        )
        assert [r["epoch"] for r in rows if r["type"] == kind] == required
    current = {i: (i, 1) for i in range(size["initial"])}
    queue = iter(queries)
    for epoch, step in enumerate(trace["rounds"], 2):
        assert len(step["delete"]) == size["churn"]
        assert len(step["put"]) == size["churn"] * 2
        old = current.copy()
        for key in step["delete"]:
            del current[key]
        current.update((key, (rid, epoch)) for key, rid in step["put"])
        assert len(current) == size["initial"]
        allowed = {
            epoch - 1: {rid for rid, _ in old.values()},
            epoch: {rid for rid, _ in current.values()},
        }
        for rev, ids in allowed.items():
            top = truth[epoch, 1, rev]
            assert len(set(top)) == K and set(top) <= ids
        for i, q in enumerate(step["queries"]):
            row = next(queue)
            rev = row["revision"]
            assert rev in ({epoch - 1} if i == 0 else {epoch - 1, epoch} if i == 1 else {epoch})
            assert row["role"] == q["role"] and row["target"] == q["target"]
            assert row["kind"] == docs[q["target"]]["kind"]
            top = truth[epoch, i, rev]
            assert row["truth"] == top and len(set(top)) == K and set(top) <= allowed[rev]
            state = old if rev == epoch - 1 else current
            assert state[q["key"]][0] == q["target"]
            matches = []
            for (key, digest, at, line, text_sha), rid in zip(
                row["hits"], row["observed"], strict=True
            ):
                if rid >= 0:
                    assert state[key] == (rid, at)
                    assert digest == docs[rid]["digest"] == text_sha
                    assert rid not in matches and line >= docs[rid]["line"]
                matches.append(rid)
            assert 0 < len(matches) <= K
            assert row["stale"] == matches.count(-1) and row["missing"] == K - len(matches)
            assert row["recall"] == len(set(matches) & set(top)) / K
            assert row["success"] == int(q["target"] in matches)
            assert row["reciprocal_rank"] == (
                1 / (matches.index(q["target"]) + 1) if q["target"] in matches else 0
            )
            assert row["latency_ms"] > 0 and math.isfinite(row["latency_ms"])
            assert math.isclose(
                row["latency_ms"], row["service_ms"] + row["arrival_slip_ms"], abs_tol=1e-5
            )
    for r in rows:
        if r["type"] == "edit":
            assert r["visible_ms"] >= r["commit_ms"] > 0 and r["deletes"] == size["churn"]
            assert r["puts"] == 2 * size["churn"]
        if cache := r.get("stats", {}).get("cache"):
            assert 0 <= cache["payload_bytes"] <= cache["budget_bytes"]
    if corpus is not None:
        assert score(corpus, ref, json.loads(json.dumps(rows))) == rows


def summary(trials):
    rows = [r for trial in trials for r in trial]

    def events(kind):
        return [r for r in rows if r["type"] == kind]

    runs = events("run")
    q = events("query")
    edit_probes = [r for r in q if r["index"] == 1]
    fixed = [r for r in q if r["index"] != 1]
    uncontended = [r for r in q if r["role"] not in ("contended", "maintenance", "pre")]
    lat = numbers(q, "latency_ms")
    edits = events("edit")
    maint = events("maintenance")
    usage = numbers(runs, "usage")
    caches = [r["stats"]["cache"] for r in runs]

    def total(resource):
        values = [s["counter_delta"].get(resource) for s in usage]
        return sum(values) if None not in values else None

    def replay_total(resource, *, epochs=False):
        samples = (
            (r["counters"] for r in events("epoch"))
            if epochs
            else (r["replay_counters"] for r in runs)
        )
        values = [s.get(resource) for s in samples]
        return sum(values) if None not in values else None

    def subset_fields(name, requests):
        # Keep the denominator and source quality tied to the displayed latency sample.
        count = len(requests)
        slots = sum(round(K * request["recall"]) for request in requests)
        return {
            name + "_n": count,
            name + "_p95_ms": percentile(numbers(requests, "latency_ms"), 0.95),
            name + "_targets": sum(numbers(requests, "success")),
            name + "_recall": slots / (K * count),
        }

    result = {
        "n": len(q),
        "trials": len(trials),
        "invalid": sum(r["stale"] + r["missing"] for r in q),
        "exact_slots": sum(round(K * r["recall"]) for r in q),
        "targets": sum(numbers(q, "success")),
        "recall": sum(round(K * r["recall"]) for r in q) / (K * len(q)),
        "hit": sum(numbers(q, "success")) / len(q),
        "mrr": stats.mean(numbers(q, "reciprocal_rank")),
        "p50_ms": percentile(lat, 0.50),
        "p95_ms": percentile(lat, 0.95),
        "p99_ms": percentile(lat, 0.99),
        "max_ms": max(lat),
        **subset_fields("uncontended", uncontended),
        **subset_fields("fixed_revision", fixed),
        **subset_fields("edit_probe", edit_probes),
        "edit_probes_new_revision": sum(r["epoch"] == r["revision"] for r in edit_probes),
        "arrival_slip_max_ms": max(numbers(q, "arrival_slip_ms")),
        "pin_wait_max_ms": max(numbers(q, "pin_wait_ms")),
        "contention_p95_ms": percentile(
            [r["latency_ms"] for r in q if r["role"] == "contended"], 0.95
        ),
        "edits": len(edits),
        "commit_p95_ms": percentile(numbers(edits, "commit_ms"), 0.95),
        "visible_p95_ms": percentile(numbers(edits, "visible_ms"), 0.95),
        "visible_max_ms": max(numbers(edits, "visible_ms")),
        "verification_max_ms": max(r["visible_ms"] - r["commit_ms"] for r in edits),
        "maintenance": len(maint),
        "maintenance_max_ms": max(numbers(maint, "ms"), default=0),
        "compactions": sum(r["action"].startswith("compact") for r in maint),
        "busy_checkpoints": sum(r["action"] == "compact-busy" for r in maint),
        "rebuilds": sum(r["stats"]["rebuilds"] for r in runs),
        "build_median_ms": stats.median(numbers(events("build"), "build_ms")),
        "open_median_ms": stats.median(numbers(events("build"), "model_open_ms")),
        "vectors": sum(numbers(runs, "vectors")),
        "calls": sum(numbers(runs, "calls")),
        "cpu_s": total("cpu_s"),
        "elapsed_s": sum(numbers(usage, "elapsed_s")),
        "replay_cpu_s": replay_total("cpu_s"),
        "replay_energy_j": replay_total("energy_j"),
        "replay_logical_read": replay_total("logical_read"),
        "epoch_logical_read": replay_total("logical_read", epochs=True),
        "energy_j": total("energy_j"),
        "read_bytes": total("read_bytes"),
        "write_bytes": total("write_bytes"),
        "logical_read": total("logical_read"),
        "logical_write": total("logical_write"),
        "scan_cache_steady": max(
            r["stats"].get("scan_cache", {}).get("payload_bytes", 0) for r in runs
        ),
        "scan_cache_hits": sum(r["stats"].get("scan_cache", {}).get("hits", 0) for r in runs),
        "scan_cache_bytes_reused": sum(
            r["stats"].get("scan_cache", {}).get("reused_bytes", 0) for r in runs
        ),
        "cache_hits": sum(c.get("hits", 0) for c in caches),
        "cache_misses": sum(c.get("misses", 0) for c in caches),
        "evictions": sum(c.get("evictions", 0) for c in caches),
        "cache_steady": max(c.get("payload_bytes", 0) for c in caches),
        "cache_max_observed": max(
            r.get("stats", {}).get("cache", {}).get("payload_bytes", 0) for r in rows
        ),
    }
    for key in (
        "inclusive_peak",
        "inclusive_steady",
        "storage_peak",
        "storage_steady",
        "model_bytes",
        "rss_peak",
        "rss_steady",
        "rss_start",
        "allocated_peak",
        "allocated_steady",
        "open_deleted_peak",
        "largest_sample_gap_ms",
    ):
        vals = numbers(usage, key)
        result[key] = max(vals) if None not in vals else None
    if all("smaps_rss" in u.get("memory_peak", {}) for u in usage):
        result["sampled_rss_peak"] = max(u["memory_peak"]["smaps_rss"] for u in usage)
        result["post_exec_vm_hwm"] = max(u["memory_peak"]["vm_hwm"] for u in usage)
        result["sampled_pss_peak"] = max(u["memory_peak"]["pss"] for u in usage)
    for kind in ("question", "identifier", "excerpt"):
        subset = [r for r in q if r["kind"] == kind]
        result[kind + "_n"] = len(subset)
        result[kind + "_targets"] = sum(numbers(subset, "success"))
        result[kind + "_hit"] = stats.mean(numbers(subset, "success")) if subset else None
    return result


def compare(a, b, per_seed, *, extension=False):
    t = RULES["thresholds"]
    ratios = {k: a[k] / b[k] for k in ("p95_ms", "p99_ms", "visible_p95_ms", "vectors")}
    conditions = {
        "valid": max(a["invalid"], b["invalid"]) <= t["stale_or_missing"],
        "recall": a["recall"] + t["recall_loss"] >= b["recall"],
        "target": a["hit"] + t["target_hit_loss"] >= b["hit"],
        "p95": ratios["p95_ms"] <= t["p95_ratio_max"],
        "each_seed": all(
            x["p95_ms"] / y["p95_ms"] <= t["per_seed_p95_ratio_max"] for x, y in per_seed
        ),
        "p99": ratios["p99_ms"] <= t["p99_ratio_max"],
        "visibility": ratios["visible_p95_ms"] <= t["visibility_p95_ratio_max"],
    }
    decision = {
        "latency_pass": all(conditions.values()),
        "failed": [key for key, value in conditions.items() if not value],
        "ratios": ratios,
    }
    if extension:
        reduced = ratios["vectors"] <= t["extension_vectors_ratio_max"]
        decision["compute_pass"] = reduced and all(
            conditions[k] for k in ("valid", "recall", "target")
        )
    return decision


def evaluate(
    paths,
    output,
    *,
    reconstruct=False,
    partial=False,
    questions=False,
    pacing=False,
    shipping=False,
):
    design = RULES
    if shipping:
        design = RULES | {
            "live": [*RULES["live"], "release-semantic", "release-hybrid"],
            "suites": {
                key: cfg | {"seeds": cfg["seeds"][:1]} for key, cfg in RULES["suites"].items()
            },
            "confirmatory": [],
        }
    if questions or pacing:
        supplement = json.loads(
            (ROOT / ("pacing.json" if pacing else "questions.json")).read_text()
        )
        design = RULES | supplement
        assert design["thresholds"] == RULES["thresholds"]
    engines = design["live"] + design["controls"]
    manifests = sorted(f for folder in paths for f in Path(folder).rglob("*-manifest.jsonl.gz"))
    if not manifests:
        raise ValueError("No replay manifests")
    aggregates = {}
    details = []
    provenance = []
    workloads = []
    seen = set()
    for path in manifests:
        (trace,) = load(path)
        if trace["suite"] == "smoke":
            continue
        prefix = path.name.removesuffix("-manifest.jsonl.gz")
        suite = trace["suite"]
        rules = design["suites"][suite]
        seed = trace["seed"]
        assert seed in rules["seeds"]
        assert {k: v for k, v in rules.items() if k not in ("model", "seeds")} == trace["size"]
        ref = load(path.with_name(prefix + "-oracle.jsonl.gz"))
        corpus = make(suite, seed) if reconstruct else None
        if corpus is not None:
            assert manifest(corpus) == trace
        machine = None
        for system in engines:
            raw = path.with_name(f"{prefix}-{system}.jsonl.gz")
            if not raw.exists() and (partial or system in design["controls"]):
                continue
            trial = load(raw)
            validate(trace, ref, trial, system, corpus=corpus)
            last = trial[-1]
            host = last["environment"]["platform"]
            assert host in ("Linux", "Darwin")
            name = suite if host == "Linux" else "mac-" + suite
            if host == "Linux":
                assert prefix == f"{suite}-{rules['model']}-{seed}"
            else:
                model = "apple" if suite == "neural" else "portable"
                assert prefix == f"{suite}-{model}-{seed}"
            if machine is None:
                machine = last["host"]
                workloads.append(
                    {
                        "suite": name,
                        "seed": seed,
                        "model": last["model"],
                        "cpu": machine["cpu"],
                        **workload(trace, ref),
                    }
                )
            assert machine == last["host"]
            if pacing:
                assert last["stats"]["encoder_batch_size"] == int(system.split("-")[-1])
            if system.startswith("release-") or pacing:
                assert last["stats"]["cache"]["budget_bytes"] == 4 * 1024**2
                assert last["stats"]["scan_cache"]["budget_bytes"] == 4 * 1024**2
                assert last["stats"]["read_grace_ms"] == 40
                if not shipping:
                    assert all(r["kind"] == "question" for r in trial if r["type"] == "query")
            key = (name, seed, system)
            if key in seen:
                raise ValueError(f"Duplicate run {key}")
            seen.add(key)
            details.append({"suite": name, "engine": system, "seed": seed, **summary([trial])})
            aggregates.setdefault(name, {}).setdefault(system, {})[seed] = trial
            provenance.append(
                {
                    "file": raw.name,
                    "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
                    "stream": trace["sha256"],
                    "platform": host,
                    "commit": last["environment"]["sha"],
                    "run": last["environment"]["run"],
                }
            )
    results = {}
    for name, systems in aggregates.items():
        required = design["live"] if name.startswith("mac-") else engines
        expected = [731] if name.startswith("mac-") else design["suites"][name]["seeds"]
        complete = all(
            system in systems and sorted(systems[system]) == expected for system in required
        )
        if not complete and not partial:
            raise ValueError(f"Missing seeds or systems in {name}")
        scores = {k: summary(list(v.values())) for k, v in systems.items()}
        comparisons = {}
        if complete and name in design["confirmatory"]:
            candidate = design["candidate"]
            pairs = [(candidate, k) for k in engines if k != candidate]
            pairs.extend(
                [
                    (design["extension"], design["extension_control"]),
                    (design["hybrid_candidate"], design["hybrid_control"]),
                ]
            )
            if pacing:
                pairs = design["pairs"]
            for a, b in pairs:
                by_seed = [(summary([systems[a][s]]), summary([systems[b][s]])) for s in expected]
                registered = (a, b) == (RULES["extension"], RULES["extension_control"])
                comparisons[f"{a}/{b}"] = compare(
                    scores[a], scores[b], by_seed, extension=registered
                )
        results[name] = {"complete": complete, "scores": scores, "gates": comparisons}
    if not partial and not set(design["suites"]) <= results.keys():
        raise ValueError("Incomplete evaluation. Use --partial for descriptive diagnostics")
    output.mkdir(parents=True, exist_ok=True)
    for filename, records in [
        ("per-seed", sorted(details, key=lambda r: (r["suite"], r["seed"], r["engine"]))),
        ("provenance", sorted(provenance, key=lambda r: (r["platform"], r["file"]))),
        ("workloads", sorted(workloads, key=lambda r: (r["suite"], r["seed"]))),
        (
            "pooled",
            [
                {"suite": suite, "engine": name, **scores}
                for suite, section in sorted(results.items())
                for name, scores in section["scores"].items()
            ],
        ),
    ]:
        with (output / f"{filename}.csv").open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(records[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    (output / "scores.json").write_text(
        json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    return results


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", type=Path, nargs="+")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--reconstruct", action="store_true")
    ap.add_argument("--partial", action="store_true")
    studies = ap.add_mutually_exclusive_group()
    studies.add_argument(
        "--shipping", action="store_true", help="Score the descriptive release regression only"
    )
    studies.add_argument("--pacing", action="store_true", help="Score the MiniLM batch study")
    studies.add_argument(
        "--questions", action="store_true", help="Score only the release question study"
    )
    args = ap.parse_args()
    results = evaluate(
        args.paths,
        args.output,
        reconstruct=args.reconstruct,
        partial=args.partial,
        questions=args.questions,
        pacing=args.pacing,
        shipping=args.shipping,
    )
    for name, section in results.items():
        print(
            name,
            len(section["scores"]),
            "systems",
            sum(d["invalid"] for d in section["scores"].values()),
            "invalid slots",
        )
        for key, gate in section["gates"].items():
            print(key, "pass" if gate["latency_pass"] else "failed " + ", ".join(gate["failed"]))


if __name__ == "__main__":
    main()
