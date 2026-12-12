# Working on LiveIndex

The base package needs Python 3.11 or newer, NumPy and SQLite with FTS5 on Linux or macOS. Run tests in a disposable environment. Use a current SQLite with the [WAL-reset fix](https://sqlite.org/wal.html#the_wal_reset_bug).

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[documents]' pytest ruff
python -m pytest -q
ruff check liveindex benchmarks tools examples tests
ruff format --check liveindex benchmarks tools examples tests
python examples/interrupt.py
vim -Nu NONE -i NONE -n -es -S tests/vim_smoke.vim
```

The last two commands exercise real process interruption and a real editor. The base test suite can run without downloading models. The [manual distribution checks](.github/workflows/release.yml) compare a built wheel and source archive with the tagged checkout, re-score the evidence and exercise the install from a separate directory. The [manual workflow](.github/workflows/measure.yml) includes the optional Chromium, OCR, image retrieval, LEANN and benchmark checks. The [evaluation guide](docs/evaluation.md) explains the isolated measurement environment. Never run benchmarks on a private directory and never commit a local index, diagnostic log or model file.

## Before opening a change

1. Reproduce a bug with the smallest shareable input. For a storage change, check the first query against an existing file as well as creation of a new index. Cover a competing reader, recovery and obsolete data.
2. Keep the revision invariant in [the storage guide](docs/storage.md). A search and its returned locations must agree on one revision. A reader that starts after a deletion commits must never retrieve that source.
3. Update the [API reference](docs/api.md) and examples when behavior changes. For workbench edits, try the offline sample at a phone width and a desktop width. Check keyboard navigation and changed-source handling.
4. Describe what you checked and any remaining limitations. For a performance claim, record the comparison, budgets, quality floors and stopping rule before evaluating new inputs. Keep raw observations separate from summary tables. A new implementation must not inherit an earlier commit's timing claims.

Use public issues for bugs with synthetic reproductions and for scoped proposals. For sensitive problems, follow [the reporting guide](SECURITY.md). Contributions must be compatible with the [MIT license](LICENSE) and preserve applicable attribution.
