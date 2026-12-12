# LiveIndex

Search a changing collection of local files and jump to the source that produced a hit. A query pins one SQLite revision before encoding. An edit publishes the text, lexical postings and compressed vectors together. Deleting a source excludes it from every later query, even if its vectors were hot.

This is the initial working library and CLI. Performance evaluation is pending.

## First search

Use Python 3.11+ with SQLite FTS5 on macOS or Linux. Run these commands from a checkout.

```sh
python -m pip install .
liveindex sync liveindex
liveindex search 'verified_bytes'
liveindex status
liveindex check --deep
```

Use `liveindex watch PATH` to keep reconciling a directory. A sync reports gaps and exits with code 2 when extraction was incomplete. Review those paths before relying on coverage. The index stores searchable plaintext in `.liveindex/index.db`. Only index trusted files you intend to keep locally.

## Python

```python
from liveindex import Index

index = Index("notes.db", bits=4, cache_bytes=2**20)
index.put("queue.py", "def resume_transfer(job): pass")
result = index.search("resume_transfer")
print(result.revision, result.hits[0].line)
index.delete("queue.py", expected_revision=result.revision)
assert not index.search("resume_transfer").hits
```

The portable encoder uses hashed features and a small synonym vocabulary. For English sentence embeddings on macOS, create a new index with `liveindex --db english.db --encoder apple sync PATH`. Apple features require a Swift compiler on first use and locally available system models.

Run `python examples/interrupt.py` after installation to kill a writer before commit and verify recovery after both an update and a rebuild.

## Credits

LiveIndex is MIT licensed. The optional research work uses [LEANN v0.3.9](https://github.com/StarTrail-org/LEANN/tree/v0.3.9). Its MIT notice is included in [NOTICE](NOTICE).
