# Reader scheduling and packed scans · prospective supplement

This experiment follows [replay 1](PROTOCOL.md). There is no new claim against an external engine. The repeated 100,000-source scan and the delay on the earlier edit probes prompted two changes. The [development-only kernel probe](scan_probe.py) measured the cost of retrieving packed data from SQLite. The new scan cache holds a prefix of those exact bytes for one revision and rebuild generation. Separately, a writer can wait briefly before the first batch of encoding when readers are already active. The grace period does not apply to a pure deletion. Both features are optional.

The 4,096-source synthetic development run and the upstream count of 110,459 eligible windows are excluded. The commit introducing this file fixes the following choices before the first evaluation of these new streams.

## Design

The [constructor](interactive.py) reads CPython v3.13.2 at the same pinned revision as replay 1 from a Git archive. It selects C, header and reStructuredText files in Doc, Include, Modules, Objects, Parser, Programs and Python. It excludes common generated sources and **does not use Lib**. It splits files into nonoverlapping 256-character windows, keeps at least 128 characters, and uses the first three distinct long tokens as a prompt. Use the first window per exact prompt. This is excerpt recovery, with no natural-language relevance claim.

Each of seeds 811, 1543 and 3907 independently shuffles the pool. Each run starts with 40,960 records. Every round replaces 256, deletes 256 and inserts 256. There are 16 rounds with 16 requests each, including paired foreground reads around edits, and around maintenance every fourth round. The hot set changes every second round. Compaction and a full rebuild alternate. The [replay 1 scheduler](replay.py), exact cosine oracle, portable 384-dimensional model, 8-bit storage, automatic cutoff and adaptive cache are common. Each configuration gets a new interpreter on the same runner within a seed, in deterministic shuffled order. Seeds can share inputs.

| Configuration | Full vectors, MiB | Packed data, MiB | Maximum grace, ms |
| --- | ---: | ---: | ---: |
| stream | 32 | 0 | 0 |
| grace | 32 | 0 | 40 |
| prefix | 8 | 24 | 0 |
| combined | 8 | 24 | 40 |
| low | 8 | 0 | 0 |
| small | 4 | 4 | 40 |

These are equal **payload ceilings** within a pair. A ceiling does not reserve memory. Report actual occupancy, sampled RSS and storage. Include model, temporary files, WAL, processor and I/O counters using the supplemental meter. No per-process energy counter is available on the Linux runner. A reader can temporarily retain blocks from an older generation. Measured RSS covers allocations beyond the cache limits.

## Decision

The primary comparison is **combined versus stream** at 32 MiB. The secondary comparison is **small versus low** at 8 MiB. Report grace and prefix individually against stream for diagnosis. Use the unmodified latency and quality thresholds from [frozen.json](frozen.json) within each pair. Require zero invalid or missing slots, all visibility checks, no pooled recall@10 or target hit@10 loss, at least 20% lower pooled p95, no seed p95 regression, and pooled p99 and verified edit p95 each at most 110% of control. Pool all requests including contention. Require the planned two rebuilds per arm per seed and enforce the byte limits. No margin is inferred from a development run. Report failed comparisons too. Never pool these scores with replay 1.

Run `python -m benchmarks.interactive --seed 811` in the measurement environment for each listed seed. Use a fresh output directory. Then run `python -m benchmarks.interactive_report evidence --reconstruct --output report` to check all three manifests, active source history, cache bounds, oracle assignments, hit coordinates, and decision margins. For a synthetic test use `--dev` with both commands in a separate directory.
