# LiveIndex · Measurement archive 0.1.0

The files in this directory are the raw observations used by the [evaluation guide](https://github.com/nazeeh111/LiveIndex/blob/v0.1.0/docs/evaluation.md). `SOURCE_COMMIT` names the release commit. Individual measurements identify their own code revisions and hosts. `publication.json` records the public measurements commit and the SHA-256 and path of each original input, including the separately distributed WebM demonstration. Verify the files here with `shasum -a 256 -c SHA256SUMS` or `sha256sum -c SHA256SUMS`.

## Layout

| Path | Contents |
| --- | --- |
| `replay/mixed`, `replay/neural`, `replay/scale` | Original Linux traces and all 16 configurations |
| `replay/mac-mixed`, `replay/mac-neural` | Local Mac portable seed and separate hosted Apple sentence seed |
| `memory` | Frozen engines with post-exec Linux memory counters. Keep separate from the original decisions |
| `interactive` | Fresh CPython C and documentation streams, cache and scheduling study |
| `questions` | Separate MiniLM study of release defaults with human questions |
| `pacing` | Independent MiniLM scheduling pairs on the 256-source streams |
| `shipping` | Descriptive release regression on the first seed of the original mixed, neural and scale workloads |
| `energy` | Short on-device Apple energy probe. Development stream only |
| `development` | Training profiles, calibration, CPU scan and file-edit probes, and excluded smoke runs |
| `checks` | Verification of exact reference scores, concurrency, document extraction, native macOS services and the offline workbench |

Each stream has a single `*-manifest.jsonl.gz` with public origins, starting lines, input digests, immutable edition IDs by array position and a schedule. The first N documents form revision 1 with numeric keys 0 through N−1. Each subsequent round deletes keys and assigns a new edition to each key in its put list. Questions reference the target edition and key. `*-oracle.jsonl.gz` records the exact top ten at every allowed snapshot and ends with encoder metadata. Files for individual engines contain one JSON object per event. The final run event has process, cache, model, file and environment counters. Gzip timestamps and wall-clock durations are observations. New trials need not have identical bytes. The isolated development/local-apple-reference folder contains the completed exact answers from the interrupted longer Mac attempt. No incomplete engine results are counted.

Inspect an event without unpacking its corpus.

```sh
python -c 'import gzip,json,sys; f=gzip.open(sys.argv[1],"rt"); print(json.dumps(json.loads(next(f)),indent=2))' replay/mixed/mixed-portable-731-live8.jsonl.gz
```

## Reproduce the tables

Use a checkout of the [release tag](https://github.com/nazeeh111/LiveIndex/tree/v0.1.0) and run the following from its root. Set `RAW` to this extracted directory. The offline scoring commands require Python 3.12, NumPy and psutil. None downloads a model. To check original source bodies as well, add `--reconstruct` to the first seven commands. The coverage check always uses the archived hashes. That option retrieves the pinned public corpora if absent.

```sh
python -m benchmarks.report "$RAW/replay" --output report/replay
python -m benchmarks.memory_report "$RAW/memory" --output report/memory.csv
python -m benchmarks.interactive_report "$RAW/interactive" --output report/interactive
python -m benchmarks.report "$RAW/questions" --questions --output report/questions
python -m benchmarks.report "$RAW/pacing" --pacing --output report/pacing
python -m benchmarks.report "$RAW/shipping" --shipping --output report/shipping
python -m benchmarks.energy "$RAW/energy" --report report/energy.csv
python -m benchmarks.coverage "$RAW" --output report/coverage.json
python tools/results.py report
```

Open `report/explorer.html` locally. The generated files can be compared with `docs/results` in the checkout. See the evaluation guide for re-encoding, fresh timings, counter limitations, input terms and the exact commits that produced the measurements. There are no model weights, private corpora, original benchmark texts or query strings in the replay manifests.
