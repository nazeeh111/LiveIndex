# LiveIndex scorecards

[Interpretation and reproduction](../evaluation.md) · [Per-seed results](replay/per-seed.csv) · [Memory supplement](memory.csv) · [Energy probe](energy.csv)

Nearest-rank request percentiles include contention probes. Verified edit time ends when a reader has checked all changed keys. Target counts use one annotated current source per request. Recall compares the returned set with exact cosine neighbors at the observed revision. MRR is mean reciprocal rank of that source.

Totals include setup, build, queries, writes and maintenance. Resource footprints use maxima across the listed seeds. Disk peaks are lower bounds from samples. End RSS includes the runtime, live index, source trace and caches. The separate memory supplement has corrected peak measurements. No wall-power measurement is available.

Each latency decision uses the unrounded values and all quality and timing conditions. Failed decisions name the missed conditions. Encoder work has its own decision only for the LEANN cache comparison. See the [frozen thresholds](../../benchmarks/frozen.json).

## 40,960 sources · Cache and scheduling

The 8 MiB default and 32 MiB “Both” combine a packed scan cache with up to 40 ms of reader priority. Baseline uses the whole budget for full vectors. Three seeds, portable encoder, code and documentation excerpts.

768 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `combined` | 99.701% | 629 | 0.6134 | 8.29 | 16.98 | 22.70 | 51.52 | 412.48 |
| `grace` | 99.701% | 629 | 0.6134 | 14.16 | 26.71 | 33.20 | 42.61 | 419.49 |
| `low` | 99.701% | 629 | 0.6134 | 14.16 | 67.61 | 171.55 | 317.04 | 391.20 |
| `prefix` | 99.701% | 629 | 0.6134 | 8.22 | 42.00 | 61.58 | 89.23 | 403.55 |
| `small` | 99.701% | 629 | 0.6134 | 12.81 | 24.35 | 31.18 | 43.03 | 408.23 |
| `stream` | 99.701% | 629 | 0.6134 | 14.32 | 67.24 | 169.28 | 258.49 | 472.29 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `combined` | 395,590 | 48.86 | 6 | 3,044.35 | 39.98 | 118.64 | 148.93 | — |
| `grace` | 395,590 | 53.58 | 6 | 3,041.47 | 39.98 | 117.52 | 138.66 | — |
| `low` | 395,590 | 54.71 | 6 | 3,212.41 | 39.98 | 119.05 | 137.16 | — |
| `prefix` | 395,590 | 49.46 | 6 | 3,149.29 | 39.98 | 116.73 | 150.25 | — |
| `small` | 395,590 | 52.18 | 6 | 3,116.69 | 39.98 | 119.40 | 140.91 | — |
| `stream` | 395,590 | 54.67 | 6 | 3,214.94 | 39.98 | 116.73 | 137.16 | — |

| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |
| --- | ---: | ---: | ---: | --- |
| `combined/stream` | 0.253 | 0.134 | 0.873 | Pass |
| `grace/stream` | 0.397 | 0.196 | 0.888 | Pass |
| `prefix/stream` | 0.625 | 0.364 | 0.854 | Pass |
| `small/low` | 0.360 | 0.182 | 1.044 | Pass |

## 256 sources · MiniLM call scheduling

Human questions, three seeds. The trailing number is the maximum inputs per uninterrupted encoder call. Compare within each pair.

192 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hybrid-1` | 67.188% | 190 | 0.8643 | 18.24 | 96.84 | 135.45 | 192.30 | 408.60 |
| `hybrid-32` | 67.188% | 190 | 0.8643 | 19.70 | 125.40 | 684.07 | 833.48 | 720.64 |
| `retain-1` | 100.000% | 187 | 0.8477 | 6.66 | 9.51 | 10.13 | 10.18 | 425.13 |
| `retain-32` | 100.000% | 187 | 0.8477 | 6.90 | 10.20 | 14.63 | 413.51 | 812.09 |
| `semantic-1` | 100.000% | 187 | 0.8477 | 7.67 | 82.11 | 121.33 | 134.23 | 457.34 |
| `semantic-32` | 100.000% | 187 | 0.8477 | 7.94 | 101.55 | 732.31 | 773.28 | 762.23 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `hybrid-1` | 2,222 | 49.94 | 3 | 6,309.22 | 87.20 | 87.87 | 192.73 | — |
| `hybrid-32` | 2,229 | 98.21 | 3 | 11,860.38 | 87.20 | 87.87 | 410.50 | — |
| `retain-1` | 2,016 | 45.36 | 3 | 6,275.78 | 87.20 | 87.73 | 195.09 | — |
| `retain-32` | 2,017 | 92.16 | 3 | 11,701.46 | 87.20 | 87.87 | 413.55 | — |
| `semantic-1` | 2,138 | 48.40 | 3 | 6,352.84 | 87.20 | 87.53 | 192.82 | — |
| `semantic-32` | 2,140 | 92.92 | 3 | 11,681.36 | 87.20 | 87.76 | 410.95 | — |

| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |
| --- | ---: | ---: | ---: | --- |
| `hybrid-1/hybrid-32` | 0.772 | 0.198 | 0.567 | Pass |
| `retain-1/retain-32` | 0.933 | 0.693 | 0.524 | Fail · p95, each_seed |
| `semantic-1/semantic-32` | 0.809 | 0.166 | 0.600 | Fail · p95 |

## 512 sources · Release defaults on questions

Human questions, MiniLM, three seeds. The release modes use the 8 MiB split. Excluding edit contenders reverses the hybrid p95 comparison. Select the corresponding measure to see it.

192 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 100.000% | 188 | 0.8672 | 4.70 | 1,169.55 | 25,744.75 | 25,950.46 | 1,445.11 |
| `faiss-sq8` | 99.323% | 188 | 0.8672 | 4.54 | 923.50 | 1,446.64 | 1,449.73 | 1,446.44 |
| `hnswlib` | 99.844% | 188 | 0.8672 | 4.37 | 902.27 | 1,431.61 | 1,446.86 | 1,431.69 |
| `hybrid` | 65.156% | 189 | 0.9182 | 5.51 | 964.47 | 1,426.75 | 1,461.00 | 1,426.04 |
| `leann-cache` | 100.000% | 188 | 0.8672 | 7,041.32 | 40,020.39 | 45,354.83 | 54,711.18 | 35,624.37 |
| `leann-compact` | 100.000% | 188 | 0.8672 | 13,833.37 | 47,058.39 | 63,520.31 | 63,683.33 | 46,675.62 |
| `leann-pruned` | 100.000% | 188 | 0.8672 | 13,955.93 | 47,672.78 | 62,836.00 | 62,896.55 | 47,072.03 |
| `leann-stored` | 100.000% | 188 | 0.8672 | 4.95 | 1,180.69 | 25,731.77 | 26,040.21 | 1,443.13 |
| `live-hybrid` | 65.417% | 189 | 0.9186 | 52.44 | 1,085.29 | 1,845.11 | 1,903.30 | 1,485.39 |
| `live-lru` | 100.000% | 188 | 0.8671 | 22.24 | 1,091.47 | 1,958.22 | 2,007.39 | 1,459.32 |
| `live-packed` | 99.844% | 188 | 0.8671 | 6.13 | 972.93 | 1,442.72 | 1,781.14 | 1,435.37 |
| `live-recompute` | 100.000% | 188 | 0.8671 | 40.25 | 1,111.43 | 1,925.54 | 1,974.90 | 1,446.50 |
| `live-rerank` | 100.000% | 188 | 0.8671 | 2,002.15 | 4,780.91 | 7,365.47 | 8,563.87 | 5,043.57 |
| `live-retain` | 100.000% | 188 | 0.8671 | 6.19 | 949.37 | 1,467.71 | 1,838.18 | 1,475.08 |
| `live4` | 100.000% | 188 | 0.8671 | 441.40 | 2,024.74 | 3,472.35 | 3,770.36 | 2,010.19 |
| `live8` | 100.000% | 188 | 0.8671 | 23.24 | 1,041.79 | 1,960.09 | 2,008.99 | 1,440.32 |
| `release-hybrid` | 65.417% | 189 | 0.9186 | 41.48 | 196.26 | 903.53 | 1,596.17 | 1,533.96 |
| `release-semantic` | 100.000% | 188 | 0.8671 | 8.64 | 145.69 | 984.36 | 1,971.05 | 1,492.87 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 5,376 | 248.14 | 6 | 25,949.21 | 88.89 | 88.89 | 472.30 | — |
| `faiss-sq8` | 2,304 | 104.96 | 0 | 9.14 | 88.33 | 88.33 | 462.59 | — |
| `hnswlib` | 2,304 | 101.25 | 0 | 147.94 | 89.02 | 89.02 | 449.48 | — |
| `hybrid` | 2,304 | 103.96 | 0 | 12.35 | 89.78 | 89.78 | 458.68 | — |
| `leann-cache` | 58,931 | 2,411.44 | 24 | 9,738.68 | 88.85 | 89.09 | 534.96 | — |
| `leann-compact` | 92,742 | 4,089.99 | 24 | 19,364.91 | 88.85 | 89.26 | 535.92 | — |
| `leann-pruned` | 92,742 | 4,042.99 | 24 | 19,139.41 | 88.94 | 88.94 | 526.97 | — |
| `leann-stored` | 5,376 | 251.08 | 6 | 26,039.64 | 89.02 | 89.02 | 476.93 | — |
| `live-hybrid` | 4,146 | 185.63 | 3 | 25,733.75 | 87.65 | 88.94 | 465.63 | — |
| `live-lru` | 4,032 | 178.67 | 3 | 26,038.74 | 87.65 | 88.94 | 469.36 | — |
| `live-packed` | 3,840 | 177.58 | 3 | 25,488.18 | 87.65 | 88.94 | 460.55 | — |
| `live-recompute` | 4,081 | 181.90 | 3 | 25,824.71 | 87.65 | 88.94 | 465.23 | — |
| `live-rerank` | 13,262 | 622.82 | 3 | 31,062.81 | 87.65 | 88.94 | 468.70 | — |
| `live-retain` | 3,852 | 175.73 | 3 | 26,169.32 | 87.65 | 88.29 | 463.39 | — |
| `live4` | 5,909 | 265.63 | 3 | 27,729.97 | 87.55 | 88.74 | 487.22 | — |
| `live8` | 4,030 | 177.66 | 3 | 25,870.44 | 87.65 | 88.94 | 468.80 | — |
| `release-hybrid` | 4,127 | 181.95 | 3 | 25,796.24 | 87.65 | 88.94 | 464.23 | — |
| `release-semantic` | 4,020 | 179.13 | 3 | 26,172.51 | 87.65 | 88.94 | 462.94 | — |

| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |
| --- | ---: | ---: | ---: | --- |
| `leann-cache/leann-compact` | 0.850 | 0.714 | 0.763 | Fail · p95 |
| LEANN encoder work | | | | Pass · 0.635 of control |
| `release-hybrid/hybrid` | 0.203 | 0.633 | 1.076 | Pass |
| `release-semantic/delta` | 0.125 | 0.038 | 1.033 | Pass |
| `release-semantic/faiss-sq8` | 0.158 | 0.680 | 1.032 | Fail · each_seed |
| `release-semantic/hnswlib` | 0.161 | 0.688 | 1.043 | Fail · each_seed |
| `release-semantic/hybrid` | 0.151 | 0.690 | 1.047 | Fail · target, each_seed |
| `release-semantic/leann-cache` | 0.004 | 0.022 | 0.042 | Pass |
| `release-semantic/leann-compact` | 0.003 | 0.015 | 0.032 | Pass |
| `release-semantic/leann-pruned` | 0.003 | 0.016 | 0.032 | Pass |
| `release-semantic/leann-stored` | 0.123 | 0.038 | 1.034 | Pass |
| `release-semantic/live-hybrid` | 0.134 | 0.533 | 1.005 | Fail · target |
| `release-semantic/live-lru` | 0.133 | 0.503 | 1.023 | Fail · each_seed |
| `release-semantic/live-packed` | 0.150 | 0.682 | 1.040 | Fail · each_seed |
| `release-semantic/live-recompute` | 0.131 | 0.511 | 1.032 | Pass |
| `release-semantic/live-rerank` | 0.030 | 0.134 | 0.296 | Pass |
| `release-semantic/live-retain` | 0.153 | 0.671 | 1.012 | Pass |
| `release-semantic/live4` | 0.072 | 0.283 | 0.743 | Pass |
| `release-semantic/live8` | 0.140 | 0.502 | 1.036 | Fail · each_seed |
| `release-semantic/release-hybrid` | 0.742 | 1.089 | 0.973 | Fail · target, each_seed |

## 1,600 sources · Mixed text and identifiers

Replay 1, portable encoder, three seeds. Control adapters serialize updates and reads. LiveIndex pins a revision.

576 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 99.896% | 402 | 0.4948 | 0.27 | 1.56 | 150.06 | 162.06 | 9.09 |
| `faiss-sq8` | 98.837% | 402 | 0.5020 | 0.13 | 0.62 | 1.70 | 3.96 | 8.27 |
| `hnswlib` | 95.625% | 403 | 0.4979 | 0.19 | 95.24 | 126.57 | 375.94 | 166.81 |
| `hybrid` | 61.285% | 522 | 0.7066 | 1.66 | 10.06 | 18.96 | 43.45 | 47.38 |
| `leann-cache` | 97.899% | 399 | 0.4899 | 88.64 | 520.82 | 668.19 | 735.11 | 657.47 |
| `leann-compact` | 97.899% | 399 | 0.4899 | 140.07 | 609.99 | 764.90 | 945.99 | 833.14 |
| `leann-pruned` | 97.899% | 399 | 0.4899 | 140.58 | 554.35 | 743.02 | 984.49 | 736.28 |
| `leann-stored` | 97.934% | 401 | 0.4940 | 0.40 | 14.03 | 372.91 | 384.97 | 28.06 |
| `live-hybrid` | 61.441% | 522 | 0.7134 | 3.16 | 11.09 | 39.71 | 53.56 | 34.23 |
| `live-lru` | 99.913% | 402 | 0.4913 | 1.58 | 8.18 | 22.29 | 36.19 | 33.41 |
| `live-packed` | 98.403% | 402 | 0.4913 | 1.27 | 7.50 | 18.66 | 45.83 | 38.42 |
| `live-recompute` | 99.913% | 402 | 0.4913 | 1.77 | 8.43 | 25.12 | 57.95 | 33.21 |
| `live-rerank` | 99.913% | 402 | 0.4949 | 5.80 | 14.90 | 40.37 | 58.75 | 44.98 |
| `live-retain` | 99.913% | 402 | 0.4913 | 1.42 | 7.99 | 23.97 | 67.32 | 32.55 |
| `live4` | 99.913% | 402 | 0.4965 | 7.85 | 18.21 | 39.91 | 67.84 | 55.43 |
| `live8` | 99.913% | 402 | 0.4913 | 1.59 | 7.84 | 24.71 | 30.54 | 34.21 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 26,304 | 2.69 | 12 | 166.50 | 8.10 | 8.10 | 72.81 | — |
| `faiss-sq8` | 7,104 | 0.84 | 0 | 4.52 | 6.34 | 6.34 | 64.00 | — |
| `hnswlib` | 7,104 | 5.43 | 0 | 380.37 | 8.51 | 11.25 | 55.17 | — |
| `hybrid` | 7,104 | 2.02 | 0 | 4.75 | 7.54 | 7.54 | 64.48 | — |
| `leann-cache` | 434,484 | 72.95 | 36 | 111.24 | 5.84 | 8.89 | 99.73 | — |
| `leann-compact` | 748,487 | 101.12 | 36 | 164.28 | 5.84 | 8.67 | 97.75 | — |
| `leann-pruned` | 748,487 | 98.86 | 36 | 150.60 | 5.99 | 8.57 | 73.50 | — |
| `leann-stored` | 26,304 | 6.33 | 12 | 389.15 | 8.50 | 8.50 | 82.39 | — |
| `live-hybrid` | 18,419 | 4.57 | 6 | 195.41 | 3.01 | 6.97 | 57.91 | — |
| `live-lru` | 17,601 | 3.56 | 6 | 215.00 | 3.01 | 7.16 | 57.67 | — |
| `live-packed` | 16,704 | 3.39 | 6 | 235.32 | 3.01 | 7.16 | 57.51 | — |
| `live-recompute` | 18,818 | 3.65 | 6 | 191.49 | 3.01 | 6.97 | 57.67 | — |
| `live-rerank` | 38,920 | 5.73 | 6 | 206.36 | 3.01 | 6.97 | 58.01 | — |
| `live-retain` | 16,704 | 3.51 | 6 | 207.90 | 3.01 | 6.95 | 63.71 | — |
| `live4` | 48,621 | 6.90 | 6 | 254.63 | 2.69 | 6.61 | 56.86 | — |
| `live8` | 17,603 | 3.52 | 6 | 253.44 | 3.01 | 6.99 | 57.64 | — |

| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |
| --- | ---: | ---: | ---: | --- |
| `leann-cache/leann-compact` | 0.854 | 0.874 | 0.789 | Fail · p95 |
| LEANN encoder work | | | | Pass · 0.580 of control |
| `live-hybrid/hybrid` | 1.103 | 2.094 | 0.722 | Fail · p95, each_seed, p99 |
| `live8/delta` | 5.018 | 0.165 | 3.762 | Fail · p95, each_seed, visibility |
| `live8/faiss-sq8` | 12.633 | 14.533 | 4.136 | Fail · p95, each_seed, p99, visibility |
| `live8/hnswlib` | 0.082 | 0.195 | 0.205 | Fail · target |
| `live8/hybrid` | 0.779 | 1.303 | 0.722 | Fail · target, p99 |
| `live8/leann-cache` | 0.015 | 0.037 | 0.052 | Pass |
| `live8/leann-compact` | 0.013 | 0.032 | 0.041 | Pass |
| `live8/leann-pruned` | 0.014 | 0.033 | 0.046 | Pass |
| `live8/leann-stored` | 0.559 | 0.066 | 1.219 | Fail · visibility |
| `live8/live-hybrid` | 0.707 | 0.622 | 1.000 | Fail · target |
| `live8/live-lru` | 0.958 | 1.109 | 1.024 | Fail · p95, each_seed, p99 |
| `live8/live-packed` | 1.045 | 1.324 | 0.890 | Fail · p95, each_seed, p99 |
| `live8/live-recompute` | 0.930 | 0.984 | 1.030 | Fail · p95 |
| `live8/live-rerank` | 0.526 | 0.612 | 0.761 | Pass |
| `live8/live-retain` | 0.982 | 1.031 | 1.051 | Fail · p95, each_seed |
| `live8/live4` | 0.431 | 0.619 | 0.617 | Pass |

## 512 sources · MiniLM and changing hot sets

Replay 1, MiniLM, three seeds. The cache controls vary full-vector retention and recomputation. Seeds are paired by runner.

192 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 100.000% | 192 | 0.9202 | 5.17 | 1,752.69 | 35,677.90 | 35,726.82 | 1,792.65 |
| `faiss-sq8` | 99.271% | 192 | 0.9176 | 4.44 | 1,175.31 | 1,798.46 | 1,873.79 | 1,797.16 |
| `hnswlib` | 99.948% | 192 | 0.9202 | 4.29 | 1,141.56 | 1,813.95 | 1,886.80 | 1,814.51 |
| `hybrid` | 66.615% | 192 | 0.9511 | 5.70 | 1,186.76 | 1,793.13 | 1,866.15 | 1,791.01 |
| `leann-cache` | 99.948% | 192 | 0.9202 | 10,253.68 | 54,835.73 | 66,514.73 | 83,669.75 | 64,617.27 |
| `leann-compact` | 99.948% | 192 | 0.9202 | 18,791.06 | 61,297.85 | 93,665.36 | 94,191.59 | 65,864.14 |
| `leann-pruned` | 99.948% | 192 | 0.9202 | 18,523.04 | 60,980.84 | 93,308.34 | 93,929.20 | 92,727.60 |
| `leann-stored` | 99.948% | 192 | 0.9202 | 5.04 | 1,770.62 | 35,732.73 | 35,874.46 | 1,817.67 |
| `live-hybrid` | 65.833% | 192 | 0.9520 | 86.54 | 1,774.27 | 2,015.93 | 2,115.33 | 1,873.68 |
| `live-lru` | 100.000% | 192 | 0.9197 | 8.50 | 1,597.78 | 1,875.26 | 2,004.51 | 1,803.00 |
| `live-packed` | 99.271% | 192 | 0.9197 | 6.35 | 1,234.39 | 1,840.44 | 1,850.78 | 1,792.48 |
| `live-recompute` | 100.000% | 192 | 0.9197 | 60.01 | 1,634.20 | 1,909.23 | 2,013.66 | 1,794.94 |
| `live-rerank` | 100.000% | 192 | 0.9197 | 2,452.46 | 6,121.73 | 9,563.35 | 9,679.63 | 8,467.89 |
| `live-retain` | 100.000% | 192 | 0.9197 | 6.35 | 1,203.45 | 1,848.46 | 1,868.81 | 1,801.25 |
| `live4` | 100.000% | 192 | 0.9169 | 638.85 | 3,204.57 | 4,052.98 | 4,471.89 | 3,528.42 |
| `live8` | 100.000% | 192 | 0.9197 | 7.86 | 1,494.46 | 1,849.34 | 1,998.91 | 1,800.32 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 5,376 | 290.44 | 6 | 35,727.59 | 88.96 | 88.96 | 494.09 | — |
| `faiss-sq8` | 2,304 | 116.11 | 0 | 7.01 | 88.40 | 88.40 | 492.78 | — |
| `hnswlib` | 2,304 | 115.01 | 0 | 7.01 | 89.09 | 89.47 | 480.55 | — |
| `hybrid` | 2,304 | 116.10 | 0 | 8.36 | 90.12 | 90.12 | 492.39 | — |
| `leann-cache` | 62,789 | 3,006.71 | 24 | 14,349.81 | 89.19 | 89.50 | 523.65 | — |
| `leann-compact` | 98,246 | 4,845.44 | 24 | 27,257.94 | 89.19 | 89.51 | 525.35 | — |
| `leann-pruned` | 98,246 | 4,788.64 | 24 | 27,177.51 | 89.27 | 89.27 | 520.32 | — |
| `leann-stored` | 5,376 | 288.21 | 6 | 35,871.48 | 89.09 | 89.09 | 499.38 | — |
| `live-hybrid` | 4,230 | 221.99 | 3 | 35,828.07 | 87.81 | 89.27 | 488.98 | — |
| `live-lru` | 4,010 | 204.44 | 3 | 35,863.06 | 87.81 | 89.27 | 486.54 | — |
| `live-packed` | 3,840 | 201.47 | 3 | 35,325.47 | 87.81 | 88.90 | 479.64 | — |
| `live-recompute` | 4,083 | 212.05 | 3 | 35,777.97 | 87.81 | 89.26 | 486.99 | — |
| `live-rerank` | 13,087 | 675.25 | 3 | 41,268.65 | 87.81 | 89.27 | 495.29 | — |
| `live-retain` | 3,847 | 203.71 | 3 | 35,862.44 | 87.81 | 89.26 | 481.48 | — |
| `live4` | 6,322 | 323.80 | 3 | 35,794.96 | 87.70 | 89.08 | 491.97 | — |
| `live8` | 4,010 | 206.77 | 3 | 35,782.73 | 87.81 | 89.26 | 492.16 | — |

| Comparison | p95 ratio | p99 ratio | Verified edit p95 ratio | Latency decision |
| --- | ---: | ---: | ---: | --- |
| `leann-cache/leann-compact` | 0.895 | 0.710 | 0.981 | Fail · p95 |
| LEANN encoder work | | | | Pass · 0.639 of control |
| `live-hybrid/hybrid` | 1.495 | 1.124 | 1.046 | Fail · recall, p95, each_seed, p99 |
| `live8/delta` | 0.853 | 0.052 | 1.004 | Fail · p95 |
| `live8/faiss-sq8` | 1.272 | 1.028 | 1.002 | Fail · p95, each_seed |
| `live8/hnswlib` | 1.309 | 1.020 | 0.992 | Fail · p95, each_seed |
| `live8/hybrid` | 1.259 | 1.031 | 1.005 | Fail · p95, each_seed |
| `live8/leann-cache` | 0.027 | 0.028 | 0.028 | Pass |
| `live8/leann-compact` | 0.024 | 0.020 | 0.027 | Pass |
| `live8/leann-pruned` | 0.025 | 0.020 | 0.019 | Pass |
| `live8/leann-stored` | 0.844 | 0.052 | 0.990 | Fail · p95 |
| `live8/live-hybrid` | 0.842 | 0.917 | 0.961 | Fail · p95 |
| `live8/live-lru` | 0.935 | 0.986 | 0.999 | Fail · p95 |
| `live8/live-packed` | 1.211 | 1.005 | 1.004 | Fail · p95, each_seed |
| `live8/live-recompute` | 0.914 | 0.969 | 1.003 | Fail · p95 |
| `live8/live-rerank` | 0.244 | 0.193 | 0.213 | Pass |
| `live8/live-retain` | 1.242 | 1.000 | 0.999 | Fail · p95, each_seed |
| `live8/live4` | 0.466 | 0.456 | 0.510 | Pass |

## 100,000 sources · Scale probe

One descriptive seed with 92 excerpt requests and eight questions. The single LiveIndex maintenance event was compaction.

100 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 98.800% | 63 | 0.4170 | 10.35 | 115.21 | 161.16 | 6,554.68 | 169.19 |
| `faiss-sq8` | 97.100% | 63 | 0.4186 | 6.38 | 29.47 | 141.00 | 148.61 | 162.37 |
| `hnswlib` | 81.600% | 50 | 0.3313 | 0.51 | 181.05 | 7,725.09 | 8,914.98 | 8,928.69 |
| `hybrid` | 59.100% | 84 | 0.6150 | 11.24 | 78.83 | 406.62 | 540.26 | 533.55 |
| `leann-cache` | 83.800% | 47 | 0.2950 | 105.69 | 519.60 | 116,306.26 | 116,899.67 | 116,914.07 |
| `leann-compact` | 83.800% | 47 | 0.2950 | 164.82 | 686.21 | 118,424.46 | 120,564.25 | 120,578.55 |
| `leann-pruned` | 83.800% | 47 | 0.2950 | 165.61 | 679.54 | 118,155.84 | 123,328.66 | 123,342.90 |
| `leann-stored` | 84.200% | 51 | 0.3347 | 0.89 | 1,629.32 | 1,716.27 | 122,287.78 | 1,729.75 |
| `live-hybrid` | 58.800% | 85 | 0.6128 | 42.73 | 157.80 | 167.25 | 180.19 | 555.30 |
| `live-lru` | 99.100% | 63 | 0.4163 | 33.78 | 147.48 | 151.47 | 158.57 | 575.53 |
| `live-packed` | 97.800% | 63 | 0.4163 | 30.72 | 136.69 | 144.50 | 149.93 | 550.93 |
| `live-recompute` | 99.100% | 63 | 0.4163 | 34.11 | 143.98 | 156.49 | 159.51 | 568.79 |
| `live-rerank` | 99.100% | 63 | 0.4170 | 36.40 | 148.87 | 160.47 | 164.32 | 572.34 |
| `live-retain` | 99.100% | 63 | 0.4163 | 33.60 | 142.95 | 153.97 | 159.70 | 582.29 |
| `live4` | 99.100% | 63 | 0.4052 | 65.87 | 177.55 | 196.50 | 198.70 | 545.64 |
| `live8` | 99.100% | 63 | 0.4163 | 33.36 | 140.25 | 151.88 | 159.57 | 553.83 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 205,100 | 14.97 | 1 | 6,551.93 | 224.97 | 370.92 | 334.64 | — |
| `faiss-sq8` | 105,100 | 8.15 | 0 | 28.03 | 115.11 | 151.96 | 221.56 | — |
| `hnswlib` | 105,100 | 133.00 | 0 | 185.20 | 250.54 | 422.83 | 348.09 | — |
| `hybrid` | 105,100 | 11.59 | 0 | 74.88 | 140.17 | 156.17 | 224.35 | — |
| `leann-cache` | 673,428 | 721.17 | 5 | 405.54 | 93.80 | 281.60 | 422.05 | — |
| `leann-compact` | 820,002 | 742.58 | 5 | 526.88 | 93.80 | 281.60 | 351.67 | — |
| `leann-pruned` | 820,002 | 751.52 | 5 | 515.78 | 103.27 | 279.78 | 306.65 | — |
| `leann-stored` | 205,100 | 256.34 | 1 | 122,291.28 | 250.73 | 423.20 | 420.87 | — |
| `live-hybrid` | 105,664 | 21.52 | 0 | 824.99 | 98.15 | 293.03 | 220.26 | — |
| `live-lru` | 105,345 | 20.38 | 0 | 834.24 | 98.15 | 293.03 | 220.25 | — |
| `live-packed` | 105,100 | 19.92 | 0 | 832.18 | 98.15 | 293.03 | 221.73 | — |
| `live-recompute` | 105,587 | 20.25 | 0 | 834.26 | 98.15 | 293.03 | 221.08 | — |
| `live-rerank` | 108,411 | 20.46 | 0 | 825.23 | 98.15 | 294.24 | 220.20 | — |
| `live-retain` | 105,100 | 20.86 | 0 | 853.65 | 98.15 | 293.03 | 542.64 | — |
| `live4` | 110,680 | 23.42 | 0 | 732.50 | 78.89 | 239.04 | 200.92 | — |
| `live8` | 105,345 | 20.28 | 0 | 831.65 | 98.15 | 295.72 | 222.79 | — |

## 100,000 sources · Release check

The two release modes and 16 earlier configurations share one runner and the already observed scale trace. This check is descriptive.

100 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 98.800% | 63 | 0.4170 | 9.76 | 121.13 | 165.82 | 6,664.18 | 171.66 |
| `faiss-sq8` | 97.100% | 63 | 0.4186 | 6.39 | 32.06 | 161.59 | 165.23 | 178.58 |
| `hnswlib` | 81.600% | 50 | 0.3313 | 0.49 | 199.36 | 7,562.43 | 8,610.07 | 8,623.66 |
| `hybrid` | 59.100% | 84 | 0.6150 | 12.06 | 84.20 | 419.61 | 573.65 | 567.28 |
| `leann-cache` | 83.800% | 47 | 0.2950 | 111.43 | 574.30 | 117,240.39 | 118,040.14 | 118,056.52 |
| `leann-compact` | 83.800% | 47 | 0.2950 | 171.13 | 703.96 | 117,551.85 | 117,766.22 | 117,780.90 |
| `leann-pruned` | 83.800% | 47 | 0.2950 | 171.33 | 695.74 | 116,945.09 | 117,522.61 | 117,536.88 |
| `leann-stored` | 84.200% | 51 | 0.3347 | 0.88 | 1,504.89 | 1,617.72 | 113,857.04 | 1,632.32 |
| `live-hybrid` | 58.800% | 85 | 0.6128 | 42.50 | 162.45 | 183.92 | 184.51 | 590.73 |
| `live-lru` | 99.100% | 63 | 0.4163 | 33.96 | 148.30 | 168.13 | 169.93 | 572.16 |
| `live-packed` | 97.800% | 63 | 0.4163 | 31.55 | 144.98 | 165.92 | 166.75 | 594.20 |
| `live-recompute` | 99.100% | 63 | 0.4163 | 34.52 | 151.00 | 173.27 | 176.04 | 590.21 |
| `live-rerank` | 99.100% | 63 | 0.4170 | 37.32 | 157.23 | 164.93 | 186.59 | 600.42 |
| `live-retain` | 99.100% | 63 | 0.4163 | 33.61 | 152.56 | 192.84 | 195.16 | 629.52 |
| `live4` | 99.100% | 63 | 0.4052 | 66.35 | 195.14 | 198.70 | 203.36 | 543.06 |
| `live8` | 99.100% | 63 | 0.4163 | 33.50 | 149.35 | 167.07 | 180.11 | 592.84 |
| `release-hybrid` | 58.800% | 85 | 0.6128 | 39.92 | 96.08 | 146.19 | 148.70 | 598.93 |
| `release-semantic` | 99.100% | 63 | 0.4163 | 33.87 | 82.73 | 164.66 | 170.69 | 593.22 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 205,100 | 16.47 | 1 | 6,661.63 | 224.97 | 370.92 | 334.86 | — |
| `faiss-sq8` | 105,100 | 8.74 | 0 | 29.18 | 115.11 | 124.57 | 221.78 | — |
| `hnswlib` | 105,100 | 157.15 | 0 | 203.56 | 250.54 | 422.83 | 348.11 | — |
| `hybrid` | 105,100 | 12.88 | 0 | 80.17 | 140.17 | 177.56 | 224.52 | — |
| `leann-cache` | 673,428 | 925.95 | 5 | 445.39 | 93.80 | 281.65 | 430.11 | — |
| `leann-compact` | 820,002 | 932.66 | 5 | 538.34 | 93.80 | 281.90 | 353.26 | — |
| `leann-pruned` | 820,002 | 919.39 | 5 | 526.41 | 103.27 | 277.65 | 306.06 | — |
| `leann-stored` | 205,100 | 303.33 | 1 | 113,860.80 | 250.73 | 423.20 | 421.17 | — |
| `live-hybrid` | 105,664 | 24.86 | 0 | 871.25 | 98.15 | 293.07 | 222.00 | — |
| `live-lru` | 105,345 | 23.53 | 0 | 835.52 | 98.15 | 293.04 | 228.21 | — |
| `live-packed` | 105,100 | 22.91 | 0 | 834.30 | 98.15 | 293.04 | 224.14 | — |
| `live-recompute` | 105,587 | 23.58 | 0 | 881.84 | 98.15 | 293.04 | 222.75 | — |
| `live-rerank` | 108,411 | 23.76 | 0 | 875.42 | 98.15 | 293.04 | 225.81 | — |
| `live-retain` | 105,100 | 26.03 | 0 | 850.48 | 98.15 | 293.04 | 550.14 | — |
| `live4` | 110,680 | 26.54 | 0 | 737.31 | 78.89 | 235.35 | 205.78 | — |
| `live8` | 105,345 | 23.49 | 0 | 882.88 | 98.15 | 293.04 | 224.09 | — |
| `release-hybrid` | 105,664 | 24.63 | 0 | 912.23 | 98.15 | 293.04 | 230.67 | — |
| `release-semantic` | 105,345 | 23.56 | 0 | 830.42 | 98.15 | 293.04 | 228.70 | — |

## 1,600 sources · Release check

A descriptive run of all 18 configurations on the first original mixed seed. No fresh performance decision.

192 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 99.844% | 110 | 0.4380 | 0.39 | 4.79 | 215.53 | 223.70 | 19.71 |
| `faiss-sq8` | 99.010% | 110 | 0.4383 | 0.22 | 4.07 | 15.90 | 21.44 | 20.54 |
| `hnswlib` | 95.156% | 109 | 0.4359 | 0.23 | 141.19 | 165.74 | 211.79 | 217.17 |
| `hybrid` | 59.740% | 168 | 0.6623 | 2.52 | 18.78 | 35.44 | 38.03 | 43.38 |
| `leann-cache` | 98.021% | 110 | 0.4384 | 124.35 | 815.66 | 897.26 | 949.77 | 902.62 |
| `leann-compact` | 98.021% | 110 | 0.4384 | 195.81 | 956.47 | 1,021.94 | 1,027.61 | 990.41 |
| `leann-pruned` | 98.021% | 110 | 0.4384 | 197.82 | 899.73 | 922.87 | 927.71 | 933.14 |
| `leann-stored` | 98.646% | 110 | 0.4407 | 0.55 | 19.74 | 485.89 | 490.23 | 35.66 |
| `live-hybrid` | 60.312% | 168 | 0.6796 | 4.92 | 17.31 | 69.12 | 78.02 | 54.75 |
| `live-lru` | 99.740% | 110 | 0.4371 | 2.61 | 12.01 | 27.81 | 37.17 | 52.28 |
| `live-packed` | 97.969% | 110 | 0.4371 | 2.06 | 11.94 | 31.41 | 36.93 | 49.98 |
| `live-recompute` | 99.740% | 110 | 0.4371 | 2.83 | 12.75 | 24.58 | 25.34 | 52.34 |
| `live-rerank` | 99.740% | 110 | 0.4380 | 9.10 | 24.06 | 80.59 | 86.86 | 63.39 |
| `live-retain` | 99.740% | 110 | 0.4371 | 2.28 | 12.51 | 41.17 | 41.34 | 51.31 |
| `live4` | 99.740% | 110 | 0.4593 | 11.97 | 31.37 | 87.27 | 108.01 | 67.41 |
| `live8` | 99.740% | 110 | 0.4371 | 2.59 | 12.38 | 37.31 | 37.76 | 54.88 |
| `release-hybrid` | 60.312% | 168 | 0.6796 | 4.45 | 7.35 | 33.57 | 43.66 | 58.70 |
| `release-semantic` | 99.740% | 110 | 0.4371 | 2.39 | 7.25 | 23.21 | 26.24 | 52.72 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 8,768 | 1.32 | 4 | 228.17 | 8.00 | 8.06 | 72.96 | — |
| `faiss-sq8` | 2,368 | 0.48 | 0 | 25.98 | 6.24 | 6.24 | 64.16 | — |
| `hnswlib` | 2,368 | 2.52 | 0 | 18.54 | 8.41 | 9.17 | 55.37 | — |
| `hybrid` | 2,368 | 1.04 | 0 | 6.68 | 7.32 | 7.64 | 64.53 | — |
| `leann-cache` | 144,556 | 35.89 | 12 | 151.65 | 5.84 | 8.62 | 99.31 | — |
| `leann-compact` | 250,407 | 50.20 | 12 | 232.06 | 5.84 | 8.60 | 97.35 | — |
| `leann-pruned` | 250,407 | 49.66 | 12 | 215.10 | 5.99 | 6.93 | 73.66 | — |
| `leann-stored` | 8,768 | 3.01 | 4 | 494.45 | 8.41 | 8.41 | 82.55 | — |
| `live-hybrid` | 6,178 | 2.37 | 2 | 276.34 | 3.00 | 7.17 | 58.15 | — |
| `live-lru` | 5,863 | 1.82 | 2 | 268.14 | 3.00 | 7.17 | 57.87 | — |
| `live-packed` | 5,568 | 1.73 | 2 | 264.75 | 3.00 | 7.17 | 57.75 | — |
| `live-recompute` | 6,319 | 1.88 | 2 | 265.85 | 3.00 | 6.96 | 57.88 | — |
| `live-rerank` | 13,308 | 3.06 | 2 | 298.43 | 3.00 | 6.51 | 58.22 | — |
| `live-retain` | 5,568 | 1.79 | 2 | 272.48 | 3.00 | 6.96 | 63.99 | — |
| `live4` | 16,964 | 3.64 | 2 | 292.61 | 2.70 | 6.57 | 56.98 | — |
| `live8` | 5,863 | 1.82 | 2 | 265.59 | 3.00 | 7.17 | 57.96 | — |
| `release-hybrid` | 6,102 | 2.20 | 2 | 269.43 | 3.00 | 7.17 | 57.73 | — |
| `release-semantic` | 5,863 | 1.76 | 2 | 264.85 | 3.00 | 7.17 | 57.60 | — |

## 512 sources · Release check

A descriptive run of all 18 configurations on the first original MiniLM seed. No fresh performance decision.

64 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 100.000% | 64 | 0.9089 | 3.53 | 746.68 | 14,735.07 | 14,735.07 | 769.36 |
| `faiss-sq8` | 98.906% | 64 | 0.9089 | 3.18 | 677.63 | 729.18 | 729.18 | 730.28 |
| `hnswlib` | 100.000% | 64 | 0.9089 | 3.37 | 664.82 | 721.90 | 721.90 | 722.90 |
| `hybrid` | 64.219% | 64 | 0.9458 | 4.31 | 663.68 | 720.92 | 720.92 | 721.58 |
| `leann-cache` | 100.000% | 64 | 0.9089 | 6,214.04 | 27,637.56 | 34,272.91 | 34,272.91 | 25,372.73 |
| `leann-compact` | 100.000% | 64 | 0.9089 | 11,532.95 | 37,745.53 | 39,084.49 | 39,084.49 | 27,443.60 |
| `leann-pruned` | 100.000% | 64 | 0.9089 | 11,619.11 | 38,220.34 | 39,323.97 | 39,323.97 | 27,504.07 |
| `leann-stored` | 100.000% | 64 | 0.9089 | 3.63 | 733.57 | 15,159.26 | 15,159.26 | 737.52 |
| `live-hybrid` | 62.813% | 64 | 0.9458 | 62.56 | 854.33 | 985.69 | 985.69 | 736.16 |
| `live-lru` | 100.000% | 64 | 0.9089 | 9.74 | 794.59 | 979.43 | 979.43 | 734.32 |
| `live-packed` | 99.688% | 64 | 0.9089 | 4.99 | 673.96 | 972.27 | 972.27 | 736.91 |
| `live-recompute` | 100.000% | 64 | 0.9089 | 45.47 | 791.36 | 2,090.98 | 2,090.98 | 723.30 |
| `live-rerank` | 100.000% | 64 | 0.9089 | 1,480.80 | 3,654.27 | 4,483.93 | 4,483.93 | 722.34 |
| `live-retain` | 100.000% | 64 | 0.9089 | 5.01 | 671.59 | 997.72 | 997.72 | 732.57 |
| `live4` | 100.000% | 64 | 0.9085 | 449.20 | 1,863.46 | 2,288.19 | 2,288.19 | 728.89 |
| `live8` | 100.000% | 64 | 0.9089 | 8.73 | 741.93 | 981.84 | 981.84 | 864.22 |
| `release-hybrid` | 62.813% | 64 | 0.9458 | 53.60 | 698.89 | 917.54 | 917.54 | 814.20 |
| `release-semantic` | 100.000% | 64 | 0.9089 | 8.11 | 657.02 | 993.51 | 993.51 | 814.81 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `delta` | 1,792 | 63.33 | 2 | 14,736.69 | 88.95 | 88.95 | 492.20 | — |
| `faiss-sq8` | 768 | 26.59 | 0 | 4.65 | 88.39 | 88.39 | 486.59 | — |
| `hnswlib` | 768 | 25.90 | 0 | 10.02 | 89.08 | 89.08 | 482.07 | — |
| `hybrid` | 768 | 26.39 | 0 | 5.68 | 90.11 | 90.11 | 488.83 | — |
| `leann-cache` | 20,931 | 687.59 | 8 | 6,102.22 | 89.14 | 89.34 | 522.31 | — |
| `leann-compact` | 32,757 | 1,098.60 | 8 | 11,660.55 | 89.14 | 89.21 | 519.18 | — |
| `leann-pruned` | 32,757 | 1,114.79 | 8 | 11,671.83 | 89.22 | 89.22 | 515.99 | — |
| `leann-stored` | 1,792 | 65.38 | 2 | 15,160.26 | 89.08 | 89.08 | 502.27 | — |
| `live-hybrid` | 1,426 | 49.82 | 1 | 14,803.15 | 87.81 | 89.28 | 484.96 | — |
| `live-lru` | 1,338 | 46.72 | 1 | 14,849.98 | 87.81 | 88.36 | 487.78 | — |
| `live-packed` | 1,280 | 45.01 | 1 | 14,858.76 | 87.81 | 88.02 | 478.61 | — |
| `live-recompute` | 1,362 | 47.52 | 1 | 14,992.43 | 87.81 | 88.36 | 487.31 | — |
| `live-rerank` | 4,441 | 155.86 | 1 | 17,282.08 | 87.81 | 89.28 | 488.13 | — |
| `live-retain` | 1,280 | 45.01 | 1 | 14,805.84 | 87.81 | 88.02 | 481.88 | — |
| `live4` | 2,172 | 74.72 | 1 | 16,142.24 | 87.70 | 89.08 | 488.44 | — |
| `live8` | 1,334 | 47.22 | 1 | 15,071.35 | 87.81 | 88.36 | 487.74 | — |
| `release-hybrid` | 1,419 | 48.86 | 1 | 14,776.18 | 87.81 | 89.28 | 484.96 | — |
| `release-semantic` | 1,338 | 46.89 | 1 | 14,785.57 | 87.81 | 88.36 | 488.56 | — |

## 1,600 sources · Mac energy probe

One local Mac seed with competing work. The process energy counter is an OS estimate in joules. Compare only within this workload.

192 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `live-hybrid` | 60.312% | 168 | 0.6796 | 11.34 | 509.02 | 652.74 | 719.38 | 825.38 |
| `live-lru` | 100.000% | 110 | 0.4371 | 5.12 | 262.79 | 498.65 | 566.85 | 789.10 |
| `live-packed` | 97.969% | 110 | 0.4371 | 4.74 | 306.38 | 489.77 | 504.46 | 713.43 |
| `live-recompute` | 100.000% | 110 | 0.4371 | 7.45 | 374.89 | 672.95 | 1,132.37 | 935.58 |
| `live-rerank` | 100.000% | 110 | 0.4380 | 35.55 | 379.60 | 427.34 | 470.80 | 402.25 |
| `live-retain` | 100.000% | 110 | 0.4371 | 3.87 | 150.12 | 267.18 | 276.80 | 545.63 |
| `live4` | 100.000% | 110 | 0.4593 | 180.34 | 508.61 | 656.99 | 672.28 | 537.45 |
| `live8` | 100.000% | 110 | 0.4371 | 4.30 | 385.80 | 452.12 | 456.56 | 942.06 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `live-hybrid` | 6,174 | 3.93 | 2 | 6,989.77 | 3.00 | 6.30 | 48.64 | 2.07 |
| `live-lru` | 5,869 | 3.03 | 2 | 7,022.32 | 3.00 | 6.60 | 52.53 | 1.67 |
| `live-packed` | 5,568 | 3.07 | 2 | 7,767.74 | 3.00 | 5.86 | 48.00 | 1.61 |
| `live-recompute` | 6,315 | 3.46 | 2 | 10,888.87 | 3.00 | 6.60 | 44.66 | 1.73 |
| `live-rerank` | 13,408 | 4.41 | 2 | 4,583.47 | 3.00 | 6.20 | 63.72 | 2.49 |
| `live-retain` | 5,579 | 2.70 | 2 | 3,570.37 | 3.00 | 6.26 | 70.16 | 1.51 |
| `live4` | 17,019 | 5.41 | 2 | 3,887.83 | 2.69 | 6.00 | 55.61 | 2.95 |
| `live8` | 5,864 | 3.02 | 2 | 5,915.40 | 3.00 | 6.60 | 57.09 | 1.68 |

## 512 sources · Apple sentence model

One macOS runner, Apple sentence model. Shared model storage is unknown. This machine is separate from the local Mac energy probe.

64 queries per configuration. Times are milliseconds. Storage includes model files when known. Memory and storage are MiB. A dash indicates an unavailable counter.

| Configuration | Recall@10 | Targets | MRR | p50 | p95 | p99 | Max | Verified edit p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `live-hybrid` | 57.500% | 63 | 0.7312 | 342.02 | 2,932.41 | 3,452.40 | 3,452.40 | 2,671.51 |
| `live-lru` | 100.000% | 30 | 0.2587 | 160.75 | 1,907.25 | 4,817.01 | 4,817.01 | 1,918.86 |
| `live-packed` | 99.219% | 30 | 0.2587 | 14.11 | 1,802.66 | 1,969.95 | 1,969.95 | 2,067.48 |
| `live-recompute` | 100.000% | 30 | 0.2587 | 204.52 | 2,004.24 | 2,382.93 | 2,382.93 | 2,630.00 |
| `live-rerank` | 100.000% | 30 | 0.2587 | 2,990.56 | 8,186.73 | 11,032.75 | 11,032.75 | 6,407.98 |
| `live-retain` | 100.000% | 30 | 0.2587 | 12.51 | 2,146.31 | 3,358.01 | 3,358.01 | 2,268.94 |
| `live4` | 100.000% | 30 | 0.2261 | 1,966.20 | 5,762.61 | 7,275.39 | 7,275.39 | 4,922.57 |
| `live8` | 100.000% | 30 | 0.2587 | 136.39 | 2,271.94 | 3,183.09 | 3,183.09 | 2,381.10 |

| Configuration | Encoded rows | CPU s | Rebuilds | Longest maintenance ms | Steady disk | Peak disk | End RSS | Energy J |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `live-hybrid` | 1,452 | 175.90 | 1 | 37,691.13 | — | — | 155.00 | — |
| `live-lru` | 1,391 | 143.74 | 1 | 34,114.35 | — | — | 164.20 | — |
| `live-packed` | 1,280 | 138.85 | 1 | 33,277.28 | — | — | 157.28 | — |
| `live-recompute` | 1,427 | 143.37 | 1 | 30,178.00 | — | — | 164.34 | — |
| `live-rerank` | 3,697 | 449.91 | 1 | 41,668.74 | — | — | 165.38 | — |
| `live-retain` | 1,297 | 153.29 | 1 | 42,416.80 | — | — | 168.14 | — |
| `live4` | 2,564 | 339.03 | 1 | 50,293.17 | — | — | 155.44 | — |
| `live8` | 1,377 | 158.94 | 1 | 39,523.37 | — | — | 157.41 | — |
