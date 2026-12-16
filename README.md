# <img src="liveindex/static/mark.svg" width="32" alt=""> LiveIndex

**Search your local files, notes and scanned pages, and see exactly where each hit came from.**

LiveIndex indexes a folder on your own machine. Every search returns one committed revision, so a hit never mixes an old version of one file with a new version of another. Click a hit to open the line or page region that produced it. If a file changed after indexing, the workbench asks you to refresh before it shows that hit as current.

**Try the included sample (Python 3.11+, macOS or Linux).** On Debian and Ubuntu, install `python3-venv` before creating the environment.

```sh
git clone https://github.com/nazeeh111/LiveIndex.git
cd LiveIndex
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
liveindex demo
```

Open the loopback URL it prints. The page searches **Clock drift** and opens page 2 of the scanned fieldbook. Search `DRIFT_LIMIT` in **Identifier** mode to jump to its definition in `clock.py`.

**What the measurements show.** LiveIndex is built for revision-consistent results and exact source locations, not for general speed. In the original 100,000-source replay, compressed FAISS had lower p95 latency and lower recall. Under scheduled edit contention on a 512-paragraph question workload, LiveIndex and a FAISS plus FTS5 control each found 189 of 192 target sources, and LiveIndex had the lower p95; without the edit contenders that p95 result reversed. [All results and limits](docs/evaluation.md).

[Release 0.1.0](https://github.com/nazeeh111/LiveIndex/releases/tag/v0.1.0) · [15-second demo](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex.webm) · [Python and HTTP](docs/api.md) · [Vim](integrations/vim/README.md) · [Measurements](docs/evaluation.md)

![The LiveIndex workbench showing the exact Clock drift heading on page 2 of a scanned fieldbook](docs/media/workbench.png)

## Try the sample

Use Python 3.11 or newer with SQLite FTS5 on macOS or Linux. The base install needs NumPy. On Debian or Ubuntu, install `python3-venv` before `python3 -m venv`. Start in a local checkout.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
liveindex demo
```

Use this checkout for the [literal quotation walkthrough](docs/guide.md#locate-a-quotation-across-passages). The [historical v0.1.0 wheel](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-0.1.0-py3-none-any.whl) runs the original demo with NumPy and predates the literal search fixes.

Open the loopback URL printed in the terminal. Keep the complete URL private. It contains the session key.

* **Clock drift** opens page 2 of the included fieldbook. Zoom in or move to another passage in that file.
* Choose **Identifier** and enter `DRIFT_LIMIT` to jump to the definition in [clock.py](liveindex/sample/clock.py).
* Create a note, find it, then delete it. Check the new revision. The demo database is temporary.

The seven-file sample uses saved OCR results tied to the PDF's SHA-256. No external site, account, font service or model download is needed to run it. [See the source view](docs/media/identifier.png) or [the mobile view](docs/media/page.png).

## Index your files

```sh
liveindex sync ./examples
liveindex search _before_publish --mode identifier
liveindex search "recover interrupted updates" --mode hybrid -k 5
liveindex serve --write --collection ./examples
```

The default database is `.liveindex/index.db`. Use `--db PATH` before the command to choose another. In another terminal, `liveindex watch ./examples` follows additions, edits and removals. A search sees committed changes on its next read. A scan that reports gaps exits with status 2. Check `liveindex status` for affected paths.

| For this job | Start here |
| --- | --- |
| Jump to a whole symbol | `--mode identifier` |
| Find exact punctuation or a long quotation | [`--mode literal` across passages](docs/guide.md#locate-a-quotation-across-passages) |
| Search natural language with learned embeddings | [Local MiniLM or macOS NaturalLanguage](docs/guide.md#sentence-embeddings) |
| Read a PDF, scan or photograph | [OCR, page coordinates and optional CLIP](docs/guide.md#documents-and-images) |
| Move between matches in an editor | [Vim quickfix integration](integrations/vim/README.md) |
| Tune a small index or bound RAM | [Packed codes, cache policies and exact fallback](docs/storage.md) |
| Reproduce an interrupted commit | `python examples/interrupt.py` after installation |

The default portable encoder uses signed feature hashing and a small synonym vocabulary. It is useful for the demo and offline lookup. For broader semantic coverage choose a learned encoder when you create the index. Models are never downloaded during search.

## Embed it in Python

```python
from liveindex import Index, Source

index = Index("notes.db", bits=8, cache_bytes=2**20)
index.apply([Source.text("sensor.py", "def clock_drift(): pass")])
answer = index.search("clock_drift", mode="identifier")
print(answer.revision, answer.hits[0].line)
index.delete("sensor.py", expected_revision=answer.revision)
assert not index.search("clock_drift", mode="identifier").hits
```

The [API guide](docs/api.md) and [OpenAPI file](liveindex/static/openapi.json) cover source validation, optimistic writes, HTTP requests and errors. The [CLI guide](docs/guide.md) describes installation, ingestion coverage, modes and maintenance.

## What fits in memory

LiveIndex packs text vectors to 4 or 8 bits per dimension, scans those codes in bounded batches, then recomputes or reuses full vectors near the requested cutoff. The scan cost grows with collection size. Semantic mode is approximate. Use `exact` to score every passage with the full encoder.

The default cache stores up to 4 MiB of full vectors and 4 MiB of packed scan data per instance. A caller can change both limits. Models, SQLite, temporary arrays and in-flight requests need additional RAM. [Storage and recovery](docs/storage.md) covers the tradeoffs, reclamation, read isolation and backups.

## Measured results

In a [separately frozen comparison](benchmarks/INTERACTIVE.md) on 40,960 CPython source and documentation excerpts, giving active readers up to 40 ms of priority and caching packed data reduced tail latency. All configurations recovered 7,657 of 7,680 exact neighbor slots and 629 of 768 assigned sources across three seeds.

| Cache allowance | Streaming p95 | With both changes | Verified edit p95 with both changes |
| --- | ---: | ---: | ---: |
| 8 MiB | 67.61 ms | **24.35 ms** | 408.23 ms |
| 32 MiB | 67.24 ms | **16.98 ms** | 412.48 ms |

On a separate [512-paragraph human-question workload](docs/evaluation.md#human-questions-with-release-settings), the LiveIndex hybrid configuration and the FAISS plus FTS5 control each found 189 of 192 target sources. With the scheduled contention, LiveIndex had a lower p95 (196 versus 964 ms) and a slower median (41.5 versus 5.5 ms). **Removing the 24 edit contenders reversed the p95 result** to 131 versus 7 ms.

**The general speed claim failed.** In the original [100,000-source replay](docs/evaluation.md#scale-and-storage), compressed FAISS had lower p95 and lower recall. The [LEANN extension](docs/leann.md) saved 42% and 36% of encoded rows on two smaller workloads, but missed the 20% p95 improvement threshold.

[Results and limits](docs/evaluation.md) · [All scorecards](docs/results/scorecards.md) · [Offline chart](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-results.html) · [Raw evidence](https://github.com/nazeeh111/LiveIndex/releases/download/v0.1.0/liveindex-measurements-0.1.0.tar.gz)

## Ownership and scope

The main index is a local SQLite database. It contains plaintext. Use trusted files and keep it on a local filesystem. The HTTP server binds only to loopback and starts read-only unless explicitly enabled. See [security and reporting](SECURITY.md) and [contributing](CONTRIBUTING.md).

LiveIndex is [MIT licensed](LICENSE). The optional [LEANN extension](docs/leann.md) uses the released HNSW backend through its public Python package and MessagePack protocol. LEANN's MIT notice and attribution for the bundled IBM Plex fonts are in [NOTICE](NOTICE). No pretrained weights, personal collections or benchmark corpora are included in the wheel.
