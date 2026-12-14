# Library and loopback API

The [command guide](guide.md) covers installation and model choices. The same index format is used by Python, the CLI, Vim and the workbench.

## Python

```python
from liveindex import Conflict, Index, Source, sync, verified_bytes

db = Index("field.db", bits=8, policy="adaptive")
report = sync(db, "./liveindex/sample", batch_size=16)
print(report["gaps"])

results = db.search("DRIFT_LIMIT", mode="identifier", k=3)
first = results.hits[0]
path, kind, content = verified_bytes(db, first.chunk, results.revision)
print(path, first.line, first.column, first.digest)

try:
    revision = db.apply(
        [Source.text("log-entry", "Station offset confirmed")],
        delete=["draft"],
        expected_revision=results.revision,
    )
except Conflict:
    # Read the latest revision and reconcile the intended change.
    print(db.status()["revision"])
```

### Opening and updating

`Index(path, *, encoder=None, bits=None, cache_bytes=None, scan_cache_bytes=None, read_grace_ms=40, encoder_batch_size=None, policy="adaptive", timeout=5, reuse_unchanged=True)` opens a local file or creates it and any missing parents. The default encoder is `Portable()`. Bits default to eight for a new index and the recorded width on reopen. The timeout is in seconds. An instance can be shared across threads. Each operation closes its SQLite connection after it finishes. Create independent instances after starting separate processes.

With both cache arguments omitted, 4 MiB is available for reusable float32 vectors and 4 MiB for a prefix of packed codes. Both budgets are in bytes. Providing only `cache_bytes` disables the packed cache. Providing only `scan_cache_bytes` leaves the full-vector limit at 4 MiB. Zero disables that cache. These ceilings do not include transient query arrays, older snapshots, model memory or SQLite pages. `read_grace_ms` sets a 0–1,000 ms maximum wait before write or rebuild encoding when a search is in progress on the same instance. It does not delay a pure delete. Use `encoder_batch_size` to limit one uninterrupted call to 1–32 inputs. A custom encoder can provide a `preferred_batch_size`. An explicit argument takes precedence. See [scheduling and memory](storage.md#memory-policy).

| Operation | Contract |
| --- | --- |
| `db.revision` | Latest revision at the start of this read |
| `db.put(key, text, expected_revision=n)` | Replace one logical text source, returning the committed revision |
| `db.delete(*keys, expected_revision=n)` | Remove sources by exact key. Missing keys are harmless |
| `db.apply(sources=(), delete=(), expected_revision=n)` | Replace and delete in one commit. Each key may appear once. Unchanged content keeps its revision |
| `sync(db, directory, batch_size=64, limit=33554432, force=False)` | Reconcile a root. Returns revision, processed, deleted, skipped and gaps |
| `detach(db, directory)` | Remove all indexed content owned by that root |
| `db.status()` | Source counts, gaps, SQLite version, code width, measured files, cache and inference counters |
| `db.check(deep=True)` | Check SQLite, foreign keys, lexical integrity, vector mapping and regenerated text codes. Returns the checked revision |
| `db.rebuild()` | Recompute packed text vectors and lexical postings for one revision. Raises Conflict if superseded |
| `db.compact()` | Merge postings, VACUUM and request log truncation. Inspect the returned busy flag |

The expected revision is optional in Python. Use it to protect read-modify-write operations. If a caller edits an overlapping source while encoding is in progress, the transaction can raise `Conflict`. Retry from newly read inputs. Concurrent disjoint edits can commit without a lost update. Database lock timeouts raise `sqlite3.OperationalError`.

`Source.text(key, body)` computes the SHA-256 and byte count of UTF-8 text. For a custom parser construct `Source(key, parts, digest, size, kind, issue)` with a tuple of `Part(text, line=1, column=1, page=None, box=None)`. Supply a digest of the original bytes and a stable logical key. Use `sync` for filesystem sources. The root and region fields are managed by the file and visual adapters.

### Searching and opening a result

`db.search(query, *, k=10, mode="hybrid", refine=None)` accepts 1–4,096 characters with a nonblank query, 1–1,000 hits, and a refinement depth of 0–10,000. [Choose a mode](guide.md#search-modes). For a file-backed location, `verified_bytes(db, chunk, revision)` returns the path, kind and exact original bytes. It checks the revision and file hash. A newer commit requires a fresh search even when it changed another file. Resync a changed file before trusting a previous position. The default read limit is 32 MiB.

`Results` contains `revision`, `gaps`, `elapsed_ms` and an ordered tuple `hits`. Use `as_dict()` for serialization. A hit contains the following fields.

| Fields | Meaning |
| --- | --- |
| `key`, `kind`, `root` | Absolute file key and registered root, or a logical key and null root |
| `source_revision`, `digest` | Last committed source change and original SHA-256. The source revision can be older than the query revision |
| `chunk` | Opaque signed integer locator valid for this index revision |
| `line`, `column` | One-based Unicode character coordinates for the first match or passage start |
| `page` | One-based PDF page, image frame or notebook cell when available |
| `box` | OCR rectangle as normalized left, top, width, height from the upper left. Null for full-page visual matches |
| `text`, `start`, `end` | Passage and half-open match span in Unicode code points. Zero length for no literal term or a visual match |
| `score` | Higher ranks first. Hybrid scores, negative BM25 ranks and embedding similarities are not interchangeable |

For a literal crossing passage boundaries, `chunk` identifies the passage
containing its first character. `text` begins at that passage and extends
through the match, so `text[start:end]` always contains the exact quotation.
Use the query's `revision` to open it, even when the source was last edited earlier.
[See the repeated quotation example](guide.md#locate-a-quotation-across-passages).

Custom text encoders provide `dimensions`, a persistent `fingerprint`, and `encode(list[str])` returning a finite nonzero matrix with one row per input. Use an immutable, deterministic mapping independent of batch neighbors. The fingerprint must cover model, tokenizer, preprocessing and templates. The index normalizes returned vectors. Never reuse a fingerprint for different behavior.

For the optional visual index use `VisualIndex("album.db", vision=Clip("models/clip"))` from `liveindex.visual` and `liveindex.clip`. Use `sync` to ingest the files, then `search("a coffee cup", mode="visual")`. Ordinary text queries operate on text and OCR in the same revision. Visual lookup scans the separate page embeddings. It uses the entire page as the returned location.

## HTTP

Import [the OpenAPI 3.1.1 document](../liveindex/static/openapi.json) in a client or fetch it from `/static/openapi.json` on the running server. Change the port in the server URL to match your session. The document uses the [OpenAPI schema and security scheme conventions](https://spec.openapis.org/oas/v3.1.1.html). No session key or source data is embedded in it. The [contract check](../tools/check_contract.py) validates the served document and runs every operation on a temporary index.

`liveindex --db field.db serve --port 8765` prints a URL with a random session key after the hash sign. Use the printed URL in the browser. For an API client set the Authorization header to the word Bearer, a space and the key. Specify the exact IPv4 loopback host and port. The server accepts same-origin or non-browser clients. Never publish the key, embed it in a query string or expose this server to the network.

The following client launches its own read-only session. It keeps the key in process memory and closes the server.

```python
import json
import subprocess
from urllib.request import Request, urlopen

with subprocess.Popen(
    ["liveindex", "--db", "field.db", "serve"],
    stdout=subprocess.PIPE, text=True,
) as server:
    try:
        base, token = server.stdout.readline().strip().split("#", 1)
        request = Request(
            base + "api/search",
            data=json.dumps({"query": "DRIFT_LIMIT", "mode": "identifier"}).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
        )
        with urlopen(request, timeout=30) as response:
            print(json.load(response)["hits"])
    finally:
        server.terminate()
```

JSON request bodies are limited to 1 MiB. Use `Content-Type: application/json`. All data routes require the session key. The following paths are relative to the printed origin.

| Request | Response |
| --- | --- |
| `GET /api/status` | Library status plus writable, demo, collection and name |
| `POST /api/search` | Send query, optional mode, k (1–100) and refine. Returns Results |
| `GET /api/sources?offset=0&limit=50` | Items, revision and next offset. Include revision on subsequent pages to detect drift. Maximum page size 200 |
| `GET /api/source?chunk=3&revision=1` | Verified source anchor, digest, kind, text and optional text context. For a local note, context_complete indicates whether the full text reproduces its digest |
| `GET /api/page?chunk=3&revision=1` | PNG for a verified PDF page or image frame |
| `GET /api/original?chunk=3&revision=1` | Download verified bytes for a file-backed source |
| `POST /api/changes` | One optimistic transaction for logical notes. Requires write mode |
| `POST /api/sync` | Send `{}` to scan the single configured collection. Requires write mode and a server-side collection |
| `POST /api/maintenance` | Send `{"action":"rebuild"}` or `{"action":"compact"}` in write mode |

For changes, take `expected_revision` from a response and submit at least one action. `create_only` prevents overwriting an existing name. Keys must be relative, unique in the batch and at most 1,024 characters. The API cannot use note changes to overwrite file-backed sources.

```json
{
  "expected_revision": 3,
  "upserts": [{"key": "handoff", "text": "Recheck the pier clock"}],
  "delete": ["draft"]
}
```

Success returns a JSON object with the committed revision. Error bodies contain `error`. A 400 indicates bad input, 401 a missing session key, 403 a forbidden write or origin, 404 a missing source or endpoint, 409 a revision or source conflict, and 503 a storage, encoder or rendering failure. After a client disconnect the write may have committed. Read status and the affected source before retrying.
