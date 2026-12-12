# Evaluation

**LiveIndex met two narrow criteria in the original held-out replay.** Selective refinement beat rescoring 58 candidates. The LEANN passage cache cut encoder work. **The general speed claim failed.** Neither the original LiveIndex semantic configuration nor its hybrid counterpart consistently beat all of the relevant external controls. Read the per-comparison decisions before choosing an engine.

[All scorecards](results/scorecards.md) · [Interactive results](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-results.html) · [Raw measurements](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-measurements-0.1.0.tar.gz) · [Reproduce the runs](#reproduction)

## What the tests measure

A top-ten search can be correct about the **revision**, approximate about the **nearest vectors**, and still miss the **source the user wanted**. We measured all three.

* Each request pins one revision. We checked the returned key, source digest, text hash, edition, start line range, duplicate identities and missing slots against a separate source history. The 16 Linux configurations in the original replay returned **138,880 slots** in 13,888 requests. No stale, duplicate or missing slots were found. An interrupted-write drill, editor and browser tests, OCR, full-page image search and multi-process contention were checked separately.
* Recall@10 is set overlap with the ten highest exact normalized dot products in that snapshot. The reference scores every active passage, accumulates in float64 and breaks ties by immutable edition ID. Semantic search approximates that ranking. Hybrid intentionally changes it.
* Current target hit@10 credits the one assigned live source. Human questions use their annotated SQuAD paragraph. Identifier and excerpt prompts use the source they came from. There can be other good sources. We also report the reciprocal rank of the assigned source. No answer-generation quality is inferred.

The [original freeze](https://github.com/nazeeh111/LiveIndex/commit/ba754654ab4288fa4c4e1ad64e16ef02da419528) preceded both confirmatory suites. Each comparison requires zero invalid or missing slots, successful visibility checks, no loss in pooled recall or current target hits, at least 20% lower foreground p95, no seed with a p95 regression, and p99 and verified edit p95 each within 110% of control. The separate LEANN work threshold is 20% fewer encoded rows at both quality floors. Percentiles use nearest rank and include contention probes. No result was selected by fastest trial. Three seeds do not establish statistical significance.

### Held-out inputs and overlap

Each decision used an immutable Git commit with the workload, engines and thresholds in place. The first two comparisons and the descriptive scale probe used the original freeze. Each later study used a separate commit. All times below are UTC on 12 December 2026, from the commit and GitHub Actions records. The last column counts distinct issued prompts by their full SHA-256 hashes across seeds, before replaying the same requests on each engine.

| Workload | Rule commit | Commit time | Run created | Requests per configuration | Distinct prompts |
| --- | --- | ---: | ---: | ---: | ---: |
| Mixed | [`ba75465`](https://github.com/nazeeh111/LiveIndex/commit/ba754654ab4288fa4c4e1ad64e16ef02da419528) | 05:40:44 | [05:40:56](https://github.com/nazeeh111/LiveIndex/actions/runs/48937507929) | 576 | 262 |
| MiniLM | [`ba75465`](https://github.com/nazeeh111/LiveIndex/commit/ba754654ab4288fa4c4e1ad64e16ef02da419528) | 05:40:44 | [05:40:53](https://github.com/nazeeh111/LiveIndex/actions/runs/48937503341) | 192 | 133 |
| Scale probe | [`ba75465`](https://github.com/nazeeh111/LiveIndex/commit/ba754654ab4288fa4c4e1ad64e16ef02da419528) | 05:40:44 | [05:40:59](https://github.com/nazeeh111/LiveIndex/actions/runs/48937512985) | 100 | 59 |
| Cache and scheduling | [`418da76`](https://github.com/nazeeh111/LiveIndex/commit/418da76559dc46aa03e4bed832ab56806857b040) | 06:56:03 | [06:56:11](https://github.com/nazeeh111/LiveIndex/actions/runs/48944217610) | 768 | 404 |
| Human questions | [`3ba4bdb`](https://github.com/nazeeh111/LiveIndex/commit/3ba4bdbdc0edae0b88e8ff996124dad2a8789cc3) | 07:10:35 | [07:10:46](https://github.com/nazeeh111/LiveIndex/actions/runs/48945526132) | 192 | 134 |
| Encoder batches | [`5733d49`](https://github.com/nazeeh111/LiveIndex/commit/5733d494356a9144f32749321da2b649967ab011) | 07:59:16 | [07:59:27](https://github.com/nazeeh111/LiveIndex/actions/runs/48949828238) | 192 | 109 |

The two original confirmatory workloads share material. All 1,653 distinct text hashes from the MiniLM stream were present among the 3,216 mixed hashes. The two streams issued 11 common prompts. This is evidence from related workloads. Repetitions within a stream exercise the moving hot set.

The [coverage check](results/coverage.json) compared exact hashes across eight groups of primary and development manifests. None of the six workloads listed here shared issued prompts or texts with either excluded development stream. The scale and interactive collections shared 468 potential prompts, with zero shared issued prompts or passage bodies. The separate human-question and pacing studies had zero exact text or prompt overlaps with any of the other six groups or each other. This check does not measure paraphrases, shared topics or pretraining exposure. The [reconstruction code](../benchmarks/streams.py) also records how each SQuAD slice is separated from training and calibration.

## Original paired results

Each cell with two values lists `live8` first and `live-rerank` second. Both use the same 8-bit codes and full-vector cache allowance of one eighth of the active set. The first revisits uncertain candidates near rank ten. The second refines all 58 candidates. The tested code was the original freeze. Later release changes have separate evidence below.

| Measure | 1,600 sources · portable | 512 sources · MiniLM |
| --- | ---: | ---: |
| Foreground queries per configuration | 576 | 192 |
| Exact slots recovered by each | 5,755 / 5,760 | 1,920 / 1,920 |
| Current targets recovered by each | 402 / 576 | 192 / 192 |
| Search p95, ms | **7.84** / 14.90 | **1,494.46** / 6,121.73 |
| Search p99, ms | 24.71 / 40.37 | 1,849.34 / 9,563.35 |
| Verified edit p95, ms | 34.21 / 44.98 | 1,800.32 / 8,467.89 |
| Maximum maintenance, ms | 253.44 / 206.36 | 35,782.73 / 41,268.65 |
| Encoded rows including setup | 17,603 / 38,920 | 4,010 / 13,087 |

The primary latency comparison passed in both suites, with p95 lower by **47.4% and 75.6%**. On mixed inputs the two engines chose identical sets on every request. The order differed 216 times. Mean reciprocal rank was 0.4913 versus 0.4949. Worst maintenance increased on that suite. On the learned-model stream, 142 of the requests were questions and 50 were identifiers. A 7.86 ms median for `live8` coexisted with a 1.49 s p95. The original encoder could keep the next search waiting for a whole background batch.

### External controls

* With compressed FAISS SQ8 the mixed p95 was 0.62 ms and recall was 98.84%. The hnswlib adapter returned one more assigned source than `live8` on mixed inputs, 403 versus 402, even though its vector recall was lower. On MiniLM the hnswlib and SQ8 p95s were 1,141.56 and 1,175.31 ms. Both were faster at that percentile. The stored LEANN path missed the comparison on verified edit time for mixed and on search p95 for MiniLM.
* The original semantic configuration passed against the two LEANN recomputation policies on both confirmatory suites. That result includes the expense of rebuilding their graph each edit round. These are the released HNSW backends in the [specified adapters](../benchmarks/PROTOCOL.md#engines-and-budgets). The measured lock, durability and maintenance choices matter.
* Mixed `live-hybrid` retrieved 522 of 576 targets, up from 402 for `live8`. The FAISS/FTS hybrid control also retrieved 522. LiveIndex hybrid p95 was 11.09 ms versus 10.06 ms, and p99 was 39.71 versus 18.96 ms. Both hybrids recovered all assigned targets on MiniLM. The paired hybrid latency test failed in both suites. Using only vector-neighbor recall would hide the mixed gain in target recovery.
* The exact-base-plus-delta control retained the full-precision base, overfetched around masked rows, searched the live tail and consolidated at maintenance. Its mixed p95 was 1.56 ms and p99 was 150.06 ms. Exact implementations can disagree on near-ties due to arithmetic precision and tie-breaking.

### When to cache or recompute

The [LEANN profile and extension](leann.md) explain where the backend requested repeat work. The content cache stored at most N/2 full passage vectors. Request counts include initial indexing, foreground, edits and rebuilds.

| Workload | Compact LEANN | With cache | Rows saved | Cache payload | p95 ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixed | 748,487 | 434,484 | 41.95% | 1,228,800 B | 0.854 |
| MiniLM | 98,246 | 62,789 | 36.09% | 393,216 B | 0.895 |
| Scale, descriptive | 820,002 | 673,428 | 17.87% | 76,800,000 B | 0.757 |

Both confirmatory comparisons preserved recall and target hits and passed the encoder-work criterion. Neither passed the latency criterion. Extra memory is real. On scale, the extra 73.24 MiB of cache payload bought a smaller fractional reduction in encoding work. One descriptive seed cannot extend the work claim to that size.

For LiveIndex, **retain** full vectors when the collection fits and re-encoding is expensive. On the 512-source MiniLM stream eager retention used 786,432 payload bytes and achieved 1,203.45 ms p95. Adaptive used at most 86,016 observed bytes and took 1,494.46 ms. All three of eager retention, adaptive and no retention reached full measured recall. On 100,000 sources, retaining everything used 153,600,000 bytes versus 368,640 observed for adaptive, with no p95 advantage.

**Evict** under a hard byte limit. The protected/probationary policy and plain LRU had very similar work counts on mixed inputs, 17,603 versus 17,601 rows. They tied at 4,010 MiniLM rows. The larger difference was between rescoring everything and refining a small uncertain set. There is no demonstrated general advantage over LRU. **Recompute** when a reusable full-vector cache is unaffordable. Disabling refinement altogether saved work but lost 87 exact slots on mixed and 14 on MiniLM versus adaptive.

## Scale and storage

The [100,000-source run](https://github.com/nazeeh111/LiveIndex/actions/runs/48937512985) had five rounds with 500 deletes, 500 replacements and 500 additions each. Only one maintenance event was due, a LiveIndex compaction. There was no full LiveIndex rebuild on this stream. Disk figures include documents, index and log files and sampled temporary files. The portable encoder has no weights.

| System | Recall@10 | Targets / 100 | Search p95, ms | Search p99, ms | Verified edit p95, ms | Steady MiB | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LiveIndex 8-bit | 99.1% | 63 | 140.25 | 151.88 | 553.83 | 98.15 | 295.72 |
| LiveIndex 4-bit | 99.1% | 63 | 177.55 | 196.50 | 545.64 | 78.89 | 239.0 |
| FAISS SQ8 | 97.1% | 63 | 29.47 | 141.00 | 162.37 | 115.1 | 152.0 |
| hnswlib | 81.6% | 50 | 181.05 | 7,725.09 | 8,928.69 | 250.5 | 422.8 |
| Compact LEANN | 83.8% | 47 | 686.21 | 118,424.46 | 120,578.55 | 93.8 | 281.6 |
| Rebuild plus delta | 98.8% | 63 | 115.21 | 161.16 | 169.19 | 225.0 | 370.9 |

The scale stream had 59 distinct prompts. Of 100 requests, 92 were short source-excerpt prompts, and 11 had another active document with the same prompt. The eight human-question requests came from just **four distinct prompts**. The portable semantic configuration found 0 of 8 targets. Both hybrids found 8 of 8, at ranks two through six. LiveIndex hybrid also found 77 excerpt targets for a total of 85. FAISS plus FTS5 found 76 excerpt targets for 84 overall. This sample gives very little information about general question retrieval. In the [pooled results](results/replay/pooled.csv), `question_targets` counts successes and `question_hit` is their fraction of `question_n`.

The 8-bit scan does linear work. Its measured logical reads were 5.59 GB over the whole scale run. Physical reads were often zero on the hosted filesystem. This does not establish cold-disk performance. A low steady disk footprint can still require considerable scratch space during compaction. Check both columns before sizing a deployment.

## Changes after the original replay

### Scheduling and scan memory

A [development probe](https://github.com/nazeeh111/LiveIndex/blob/measurements/runs/48942230502-1/scan.json) separated fetching compressed blocks from scoring. On 50,000 synthetic 8-bit rows, the median fetch alone took about 9 ms. In the original scale replay ordinary semantic requests were near 33 ms while edits overlapped the slowest requests. This motivated an optional prefix cache for packed blocks and a short grace period for active reads before background encoding.

We [froze a new comparison](https://github.com/nazeeh111/LiveIndex/commit/418da76559dc46aa03e4bed832ab56806857b040) before testing the changes on 40,960 CPython C and documentation windows. Each of three seeds ran 16 rounds and two full rebuilds. All six configurations recovered the same 7,657 of 7,680 exact slots and 629 of 768 assigned sources. The same latency and quality rules applied.

| Pair | Search p95, ms | p99, ms | Verified edit p95, ms | Verdict |
| --- | ---: | ---: | ---: | --- |
| 32 MiB with both changes / full-vector budget only | 16.98 / 67.24 | 22.70 / 169.28 | 412.48 / 472.29 | Pass |
| 8 MiB with both changes / full-vector budget only | 24.35 / 67.61 | 31.18 / 171.55 | 408.23 / 391.20 | Pass |

These are equal ceilings. Actual usage differed. For the 32 MiB pair the largest observed combined payload was 16,982,016 bytes versus 761,856 bytes. The sampled RSS peaks were 156,168,192 and 154,083,328 bytes including the interpreter, trace and other allocations. At 8 MiB the verified edit p95 increased 4.4%. The smaller split is the default. At 32 MiB, the grace period alone reached 26.71 ms and the packed cache alone reached 42.00 ms. See [per-seed results](results/interactive/per-seed.csv) and [design](../benchmarks/INTERACTIVE.md). These comparisons are within LiveIndex.

For multi-passage files, the [real CPython edit probe](results/file-edits.json) changed a declaration in `asyncio/base_events.py` five times. With reuse enabled, each edit encoded one passage and reused 78 unchanged codes. With reuse disabled, each encoded 79. Each update passed deep validation. Other edits can move chunk boundaries and reduce reuse.

### Human questions with release settings

The [question study](../benchmarks/QUESTIONS.md) was [fixed separately](https://github.com/nazeeh111/LiveIndex/commit/3ba4bdbdc0edae0b88e8ff996124dad2a8789cc3). It used 512 active paragraphs, the learned MiniLM encoder, an 8 MiB cache ceiling and the 40 ms read grace. All 192 requests came from human questions. There were 47, 48 and 47 distinct prompts per seed due to intentional hot-set repetition. A small index can fit entirely within the cache at this size.

**The release hybrid pair passed on this workload.** LiveIndex retrieved 189 assigned sources, as did compressed FAISS plus FTS5 with the same fusion rule. LiveIndex matched 1,256 of 1,920 pure-vector slots versus 1,251 for the control. This 65.42% versus 65.16% comparison measures agreement with vector search, not the fraction of correct answers.

| Measure | LiveIndex hybrid | FAISS SQ8 + FTS5 |
| --- | ---: | ---: |
| Median search, ms | 41.48 | 5.51 |
| Search p95, ms | 196.26 | 964.47 |
| Search p99, ms | 903.53 | 1,426.75 |
| Verified edit p95, ms | 1,533.96 | 1,426.04 |
| Encoded rows | 4,127 | 2,304 |
| Highest sampled RSS, bytes | 486,850,560 | 480,997,376 |
| Steady disk with model, bytes | 91,911,845 | 94,144,579 |

In the [per-seed data](results/questions/per-seed.csv), LiveIndex hybrid p95 was lower on all three seeds. The pooled reduction was 79.65%. Its median was slower, it encoded more rows and its verified edit p95 increased 7.57%. Every edit probe in this pair saw the older snapshot on LiveIndex and the new one on the serialized adapter. The two possible oracle sets differed by 16 slots across 24 probes. Excluding the probes left 166 targets per system in 168 requests and vector recall of 65.30% versus 65.18%. The frozen decision includes every request.

**The latency advantage depends on the scheduled interference.** With the edit contenders removed, the control had much lower p95. These additional slices explain the result. They do not change the eligibility rules or the original decision.

| Request subset | Count | LiveIndex hybrid p95 | FAISS SQ8 + FTS5 p95 | Targets per system |
| --- | ---: | ---: | ---: | ---: |
| Edit contenders only | 24 | 903.53 ms | 1,426.75 ms | 23 |
| All except edit contenders | 168 | 130.80 ms | 7.21 ms | 166 |
| Outside all contention probes | 132 | 127.55 ms | 7.12 ms | 132 |

The last row is a subset of the second. It also excludes the pre-edit readers, maintenance readers and requests competing with maintenance. The [machine-readable table](results/questions/pooled.csv) uses the prefixes `edit_probe_`, `fixed_revision_` and `uncontended_` respectively. Each subset uses its own request count, recall and assigned-source hits.

The semantic default got 188 targets and all 1,920 exact slots. Although its pooled p95 was 145.69 ms, on seed 1229 it took 879.22 ms against 859.29 ms for SQ8 and 828.24 ms for hnswlib. Those comparisons failed the no-seed-regression rule. The LEANN cache reduced encoded rows from 92,742 to 58,931 without losing either quality measure, again passing only its work criterion. See [the full decisions](results/questions/scores.json).

These timings refer to the exact commit named above. Later changes added an identifier index and corrected edge cases in highlights, note editing, first opens and image-vector handling. The release regression below keeps its own results.

### MiniLM scheduling

The [development profile](results/minilm-batches.json) found a mean call time of 1,886 ms for 32 rows and 40.7 ms for one row. On the same 96 paragraphs the smaller calls also used less CPU, 3.91 versus 5.66 seconds. No quantized rows changed on either code width. On the [next frozen workload](https://github.com/nazeeh111/LiveIndex/commit/5733d494356a9144f32749321da2b649967ab011), 256 active paragraphs from a separate slice of SQuAD competed with edits and maintenance. Each pair used 4 MiB for full vectors plus 4 MiB for the scan and the same 40 ms grace. The first value uses one input per uninterrupted call, the second allows 32.

| Mode | Exact slots, both | Targets, both | Search p95, ms | Search p99, ms | Verified edit p95, ms | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Semantic | 1,920 / 1,920 | 187 / 192 | 82.11 / 101.55 | 121.33 / 732.31 | 457.34 / 762.23 | Missed p95 |
| Hybrid | 1,290 / 1,920 | 190 / 192 | 96.84 / 125.40 | 135.45 / 684.07 | 408.60 / 720.64 | Passed |
| Eager retention, semantic | 1,920 / 1,920 | 187 / 192 | 9.51 / 10.20 | 10.13 / 14.63 | 425.13 / 812.09 | Missed p95 and per-seed test |

**The maximum stays at 32 by default.** The [selection rule](../benchmarks/PACING.md) required the first two pairs to pass. Semantic p95 improved 19.14%, short of the required 20%. If long pauses matter most, try `--encoder-batch 1`. The one-row hybrid run used 49.94 CPU seconds across seeds versus 98.21 seconds. A small, fully warm collection can also benefit from eager retention, but a new process must refill its cache. See [all seeds](results/pacing/per-seed.csv).

### Release regression

The [release code](https://github.com/nazeeh111/LiveIndex/commit/ab72c9d54d1434ae49d423a297d077a562585cf5) repeated the first listed seed of each original Linux workload with all 16 earlier configurations and both release defaults. These streams had **already been observed**. The [regression plan](../benchmarks/SHIPPING.md) makes no new performance decision. The [GitHub run](https://github.com/nazeeh111/LiveIndex/actions/runs/48951791718) used one runner per workload. No timing here replaces an original measurement.

Across the 54 runs, all **64,080 slots in 6,408 foreground queries** matched their source revision with no invalid, duplicate or missing results. All visibility checks passed. The [repeated manifests](results/coverage.json) were byte-identical after decompression. The 381 independently regenerated reference lists preserved their original membership and order. The table pairs each default with the corresponding compressed FAISS control. Latencies are in milliseconds.

| Workload | Configuration | Exact slots | Targets | Median | p95 | p99 | Verified edit p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,600 portable | LiveIndex semantic | 1,915 / 1,920 | 110 / 192 | 2.39 | 7.25 | 23.21 | 52.72 |
| 1,600 portable | FAISS SQ8 | 1,901 / 1,920 | 110 / 192 | 0.22 | 4.07 | 15.90 | 20.54 |
| 1,600 portable | LiveIndex hybrid | 1,158 / 1,920 | 168 / 192 | 4.45 | 7.35 | 33.57 | 58.70 |
| 1,600 portable | FAISS SQ8 + FTS5 | 1,147 / 1,920 | 168 / 192 | 2.52 | 18.78 | 35.44 | 43.38 |
| 512 MiniLM | LiveIndex semantic | 640 / 640 | 64 / 64 | 8.11 | 657.02 | 993.51 | 814.81 |
| 512 MiniLM | FAISS SQ8 | 633 / 640 | 64 / 64 | 3.18 | 677.63 | 729.18 | 730.28 |
| 512 MiniLM | LiveIndex hybrid | 402 / 640 | 64 / 64 | 53.60 | 698.89 | 917.54 | 814.20 |
| 512 MiniLM | FAISS SQ8 + FTS5 | 411 / 640 | 64 / 64 | 4.31 | 663.68 | 720.92 | 721.58 |
| 100,000 portable | LiveIndex semantic | 991 / 1,000 | 63 / 100 | 33.87 | 82.73 | 164.66 | 593.22 |
| 100,000 portable | FAISS SQ8 | 971 / 1,000 | 63 / 100 | 6.39 | 32.06 | 161.59 | 178.58 |
| 100,000 portable | LiveIndex hybrid | 588 / 1,000 | 85 / 100 | 39.92 | 96.08 | 146.19 | 598.93 |
| 100,000 portable | FAISS SQ8 + FTS5 | 591 / 1,000 | 84 / 100 | 12.06 | 84.20 | 419.61 | 567.28 |

The defaults preserve the original LiveIndex 8-bit and hybrid source counts on these seeds. On 100,000 sources, semantic p95 was 82.73 ms with the split cache and read grace, 149.35 ms with the earlier LiveIndex settings and 32.06 ms with SQ8. Semantic mode again missed all eight human-question requests. On the 512-source MiniLM repeat, the hybrid control had a lower p95 than LiveIndex hybrid. Results depend on both the input mix and the amount of blocking.

The 100,000-source semantic default used 98.15 MiB of steady storage and 293.04 MiB at the highest sample. RSS including runtime and trace was 228.70 MiB at the end and 287.21 MiB at its highest sample. See [all systems](results/shipping/pooled.csv), [per-run checksums](results/shipping/provenance.csv) and [machines](results/shipping/workloads.csv).

## Resource accounting and limits

A foreground reader pins a revision before allowing an edit or maintenance request to proceed. A second query is due 5 ms after the background operation starts. It can see either adjacent revision around an edit. Each response is scored against its own snapshot. On mixed inputs, all 36 such edit contenders per LiveIndex system read the earlier revision and all control adapters read the new one. The two possible oracles differed by 14 slots. Removing those requests still left hnswlib ahead on target hits, 378 versus 377. See the fixed-revision columns in [pooled.csv](results/replay/pooled.csv).

Control adapters serialize queries and native mutation. LiveIndex uses SQLite snapshots. **Verified edit visibility** runs from the write request until an additional read checks every new digest and confirms every removal. It can include a wait for a competing reader. Commit return is reported separately. Control checkpoints do not promise the same crash recovery as the library. This is a controlled interference experiment. It does not model an open-loop arrival rate or demonstrate sustained throughput.

Process CPU, I/O, counters, model load, verification, builds and maintenance are included. LiveIndex status scans are part of the measured process. On scale, `live8` recorded about 95.8 MB more logical reads across the full replay window than inside the individual epochs. Both totals are in the CSV. Storage counts the database, derived files, WAL, SHM, temporary copies, any observed open deleted files on Linux and the complete shared-on-disk model once per run. MiniLM adds 90,871,461 bytes. The counter excludes common source downloads, interpreter installation, package cache, scorer and output artifacts. The OS page cache is uncontrolled. RSS and storage overlap and should not be added.

### Memory during a run

**The original Linux high-water marks cannot isolate the engines.** Nine of the 16 scale processes reported the same 501,551,104-byte `ru_maxrss`. In a [launcher probe](https://github.com/nazeeh111/LiveIndex/blob/measurements/runs/48942230502-1/scan.json), growing the parent allocation from 1 to 160 MiB moved the child’s lifetime counter from 39,829,504 to 206,618,624 bytes. Its Linux `VmHWM` stayed near 38 MB. We kept the original counters in the raw files.

A [supplemental replay](https://github.com/nazeeh111/LiveIndex/actions/runs/48942736652) ran all 16 systems on the first seed of each workload. It used the original engine with [only the process and file meter changed](https://github.com/nazeeh111/LiveIndex/blob/4f2b54ef2a5efe558fca0d4ef95fc7b6d3b4211c/benchmarks/resources.py). The older raw counters identify the workflow and meter commit `4f2b54e`. For this run the engine revision in the table comes from the [second checkout](https://github.com/nazeeh111/LiveIndex/blob/4f2b54ef2a5efe558fca0d4ef95fc7b6d3b4211c/.github/workflows/measure.yml#L37-L43) and the [single-file overlay check](https://github.com/nazeeh111/LiveIndex/blob/4f2b54ef2a5efe558fca0d4ef95fc7b6d3b4211c/.github/workflows/measure.yml#L99-L103). Its timings do not enter any earlier decision. The table is in **MiB**. Resident set size (RSS) includes the runtime, input trace, model and caches. Proportional set size (PSS) divides shared pages among processes.

| Workload and configuration | Start RSS | After build | Sampled peak RSS | End RSS | Sampled peak PSS | VmHWM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,600 portable · LiveIndex 8-bit | 44.28 | 47.29 | 57.67 | 57.61 | 44.08 | 57.67 |
| 512 MiniLM · LiveIndex 8-bit | 39.50 | 468.52 | 487.35 | 487.29 | 473.75 | 487.35 |
| 512 MiniLM · FAISS SQ8 | 39.39 | 487.28 | 495.24 | 495.20 | 481.73 | 495.24 |
| 100,000 · LiveIndex 8-bit | 138.12 | 210.97 | 287.18 | 229.19 | 273.74 | 472.20 |
| 100,000 · LiveIndex 4-bit | 138.12 | 189.77 | 249.65 | 205.63 | 236.21 | 472.20 |
| 100,000 · LiveIndex retain all | 138.04 | 526.74 | 557.54 | 550.83 | 544.17 | 563.80 |
| 100,000 · Compact LEANN | 138.09 | 208.34 | 779.47 | 353.71 | 765.62 | 779.47 |
| 100,000 · LEANN with cache | 138.01 | 217.80 | 865.77 | 427.20 | 851.97 | 865.77 |
| 100,000 · FAISS SQ8 | 138.06 | 213.50 | 461.35 | 221.59 | 447.96 | 472.06 |
| 100,000 · hnswlib | 138.03 | 343.07 | 487.83 | 348.06 | 474.40 | 487.83 |
| 100,000 · Rebuild plus delta | 138.04 | 317.77 | 512.03 | 334.65 | 498.65 | 627.46 |

The meter started after parsing the input and before loading the model and building the index. It read Linux `smaps_rollup` at phase boundaries and at a 20 ms target interval. Peaks are lower bounds. Across the 48 runs the largest gap was 341.08 ms. The process high-water mark `VmHWM` includes earlier allocations. On the 100,000-source 8-bit run, it was already 472.20 MiB when sampling started.

See [all 48 runs](results/memory.csv) for start and end counters, full-vector payload, actual sampling gaps, logical storage including the model, filesystem allocation excluding the model and temporary files still open after unlinking. On the same 8-bit run the index occupied 307,265,536 allocated bytes at the highest sample and 102,916,096 at the end. Peak samples can differ between repeats.

### Energy

Only the local Mac exposed usable per-process energy readings. The OS estimates joules with `proc_pid_rusage` v6 `ri_energy_nj`. On one 1,600-source portable seed, `live8` recorded 1.68 J and `live-rerank` recorded 2.49 J for the whole run. The computer was busy with other work. The Linux runs and the hosted Mac returned no usable per-process energy deltas. Blank fields mean unavailable. We did not measure total machine power or battery discharge.

Two local runs of the long Apple sentence workload were interrupted by the execution environment before saving any engine results. The [hosted Mac run](https://github.com/nazeeh111/LiveIndex/actions/runs/48944594518) finished all eight systems. That workflow ran at `3e29929` and [checked out the original engine](https://github.com/nazeeh111/LiveIndex/blob/3e29929dae1877c301f74615765833004b116dd8/.github/workflows/measure.yml#L38-L44). It [set the recorded revision to that checkout](https://github.com/nazeeh111/LiveIndex/blob/3e29929dae1877c301f74615765833004b116dd8/.github/workflows/measure.yml#L61-L66) before the replay, which explains `ba75465` in the eight engine logs. Its top-ten sets matched the independently saved exact reference on the local Mac, though three of 72 lists differed in order and some floating-point scores differed. Shared Apple model storage is unknown, so model-inclusive disk totals for those runs are blank.

On the [shorter local Apple development trace](../benchmarks/ENERGY.md), all six configurations recovered 180 of 180 exact slots and 14 of 18 assigned sources. These results provide per-process cost observations only.

| Policy | Encoded rows | Full payload at end | Build plus replay J | Replay J |
| --- | ---: | ---: | ---: | ---: |
| Eager retention | 170 | 262,144 B | 14.71 | 2.71 |
| No reusable full vectors | 202 | 0 B | 19.61 | 6.18 |
| LRU | 198 | 32,768 B | 17.83 | 5.21 |
| Adaptive | 200 | 32,768 B | 18.15 | 4.67 |
| Packed only | 170 | 0 B | 14.30 | 2.58 |
| Release semantic | 198 | 49,152 B | 18.73 | 5.70 |

The release configuration also held 67,072 bytes of scan data. See [energy.csv](results/energy.csv) for CPU, elapsed time, I/O, payload limits and storage. This stream was already used for development. It cannot establish a general energy or latency win.

The original Linux jobs ran on different CPU models across seeds, with all configurations paired on the same machine within each seed. [Workload metadata](results/replay/workloads.csv) lists CPUs, request counts, distinct prompts and ambiguities. The hot set, edit times and deletion schedule are generated. No claim about production traffic, power-loss survival, secure erasure, arbitrary languages, offline model quality in general or 100,000-source learned retrieval follows from these tests.

## Integrity and failure checks

[A second scoring implementation](../benchmarks/verify_exact.py) reconstructed the corpora and regenerated all document and query vectors. It maintained a key-to-edition map and scored only active rows in float64 blocks, including both allowed snapshots for an edit contender. All 2,181 ordered top tens matched. The [1,533 portable rankings](results/exact-cpu.json) covered mixed, scale and interactive. The [648 MiniLM rankings](results/exact-model.json) covered neural, questions and pacing. The maximum absolute score difference was zero for portable and about 1.47 × 10⁻⁷ for MiniLM. This checks the reference calculation. Reusing the same encoders does not establish relevance.

[The recovery drill](../examples/interrupt.py) kills an unpublished write and an unpublished rebuild after dirty pages have spilled to WAL. It reopens the database after each interruption, checks the earlier committed deletion across modes and performs another write. [The contention test](../tools/concurrency.py) uses independent processes and validates source identities, contents, coordinates and revisions during maintenance. The [240-revision Linux run](results/concurrency.json) verified 4,898 reader queries, published 146 concurrent rebuilds and rejected 37 superseded ones. The first run of this check caught a partial lexical highlight on a symbol with an underscore. The corrected run passed before the exact ranking check. These tests do not simulate a storage device lying about sync.

[Two storage-pressure checks](../tests/test_storage_pressure.py) forced a database-full error during a transactional replacement and a no-space error after part of a rebuild had been staged. The previous content stayed searchable, a committed deletion stayed absent, and writes and maintenance succeeded on retry. These tests do not fill the host filesystem.

The [installed HTTP contract check](results/contract.json) exercised all nine OpenAPI operations, including unauthenticated access and conflict responses. The [real browser test](results/browser-check.json) covers an installed CLI, local page preview, an identifier, note creation and removal, external ingestion gaps, whitespace and exact key preservation. The [Tesseract path](results/ocr-check.json) and [macOS Vision](results/apple-check.json) both located the heading on page two of the sample scan. The [visual test](results/photo-check.json) used two text-free PDF pages containing the cat and coffee photos, then swapped the images, rebuilt and deleted the document. The CLIP assets total 155,845,627 bytes. These are functional checks with very few inputs. Neither OCR accuracy nor image-retrieval recall has been benchmarked at scale.

## Reproduction

The release includes [raw records and checksums](https://github.com/nazeeh111/LiveIndex/releases/tag/v0.1.0). [Archive instructions](../benchmarks/ARCHIVE.md) give offline scoring commands. To verify a downloaded release, place its seven assets together in a fresh directory, use a clean checkout of the tag and run the following with Python 3.12. The output location must be empty. The seven scorers are independent of the native engine installations.

```sh
python -m pip install numpy==2.3.5 psutil==7.2.2
python tools/check_release.py ./assets --extract .work/check/raw --rescore
```

Use `--reconstruct` in place of `--rescore` to fetch original public inputs if absent and verify every manifest and full source line bound. For fresh timings clone the project and check out the [original engine commit](https://github.com/nazeeh111/LiveIndex/tree/ba754654ab4288fa4c4e1ad64e16ef02da419528). The Linux jobs used Ubuntu 24.04 and Python 3.12. The deliberately small LEANN environment below exercises only HNSW and the controlled embedding service. It may not support the full upstream CLI. The project itself works without any benchmark dependencies.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r benchmarks/requirements.txt
python -m pip install --only-binary=:all: --no-deps leann-core==0.3.9 leann-backend-hnsw==0.3.9
python -m pip install .
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1 TOKENIZERS_PARALLELISM=false PYTHONHASHSEED=0
mkdir -p evidence
python -m benchmarks.models
python -m benchmarks.streams mixed 731 .work/mixed-731.json
for seed in 731 1649 2729
do
  python -m benchmarks.replay --suite mixed --seed "$seed" --model portable --output evidence/mixed
  python -m benchmarks.replay --suite neural --seed "$seed" --model minilm --output evidence/neural
done
python -m benchmarks.replay --suite scale --seed 4831 --model portable --output evidence/scale
```

Use fresh output directories. The exact oracle runs in a separate process before each group. The harness shuffles the system order by seed and records the same trace digest per group. Use the release checkout to score the results. See [the manual workflow](../.github/workflows/measure.yml) for optional native and operating-system configurations and the [complete origin and hash record](../benchmarks/publication.json) for each released input.

### Public sources

* [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/) by Pranav Rajpurkar, Jian Zhang, Konstantin Lopyrev and Percy Liang, CC BY-SA 4.0. The reconstructors select, order and associate questions with source paragraphs. The [download helper](../benchmarks/profile.py) pins both JSON hashes. Keep applicable attribution and share-alike terms with reconstructed or adapted material.
* [CPython v3.13.2](https://github.com/python/cpython/tree/4f8bb3947cfbc20f970ff9d9531e1132a9e95396) under its [upstream license and incorporated notices](https://github.com/python/cpython/blob/v3.13.2/LICENSE). The scripts construct source excerpts, identifiers and synthetic revisions. No checkout is part of the release.
* [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) and [CLIP](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/6ef1ebc8b0766a7a8d11b146462c99cdf74dd22d) are pinned separately. Check [the model instructions](guide.md#sentence-embeddings) before staging weights.
* [scikit-image sample data](https://scikit-image.org/docs/stable/api/skimage.data.html) supplies the CC0 images Chelsea by Stefan van der Walt and coffee by Rachel Michetti. [The check](../tools/check_visual.py) pins their individual hashes.
