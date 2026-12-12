# Why a result belongs to one revision

A file is the replacement unit. A chunk is a passage with a location. The SQLite database owns source hashes, text, lexical postings, packed vector blocks and the corpus revision. It uses foreign keys, write-ahead logging and full synchronous commits. There is no second index file to publish between two commits.

## Existing databases

The current format is 3. Opening a development database from formats 1 or 2 checks the application ID, encoder and code width before upgrading it. The migration keeps corpus and source revisions. Version 1 gains an identity marker and incomplete-scan records. Both gain a partial index of chunks that continue a line. This lets identifier mode check mid-line cuts without a complete text scan. Earlier development clients can reject the new version. Back up an older database before upgrading and stop older clients.

Older development builds could omit whitespace-only parts of a logical note. Opening a note now checks the concatenated passages against the recorded original digest. If they differ, the workbench shows a read-only passage. Restore the original text through the CLI or library. An upgrade cannot recover omitted bytes. Reconcile files with `sync --force` to regenerate their passages from the original inputs.

## Reader and writer timeline

1. A reader starts a transaction and reads the revision before computing its query embedding. This first read pins the snapshot.
2. A writer extracts a new source and computes its changed embeddings outside the write transaction. Identical text in a multi-part replacement can reuse packed codes from the old source, with new IDs and locations. The eager retain policy fills the full cache instead. Encoder identity is fixed.
3. The writer starts an immediate transaction and validates its base revision or touched keys. Replacing a source deletes the previous chunks, triggers lexical removal and removes the old vector rows. New postings, codes, any visual pages and the new revision commit together.
4. The earlier reader can finish against the old version. Every reader pinning after the commit excludes the deletion. A preexisting search result cannot be navigated as current after a new commit. Opening a file verifies its original bytes against the indexed hash.
5. The writer drops removed cache keys. Another process observes drift at its next read and invalidates its local cache. An old query cannot repopulate a newer cache generation. Replacing the database file requires reopening the handle.

A scan across many files uses several such commits. It does not promise an atomic snapshot of the operating system's directory tree. For an all-or-nothing group, use `Index.apply` and set `expected_revision`. For external readers, gaps record incomplete reconciliation and extraction errors.

## Packed scoring

A block stores consecutive live records. Each record has an eight-byte ID, a four-byte scale and either one signed byte per dimension or two signed levels per byte. A 384-dimensional text vector uses 396 or 204 bytes before SQLite overhead. An uncompressed float32 vector alone takes 1,536 bytes. These figures exclude source text, postings, WAL, free space, model weights and caches.

The scanner scores blocks in bounded groups and retains top candidates. It performs linear work in the number of vectors. The default 8-bit semantic policy keeps k plus 48 candidates. Near the rank-k boundary it recomputes those whose packed score lies within two row scales of the midpoint of k and k+1. The 4-bit variant adds 128 candidates. If the whole candidate set fits inside k, it reranks all of it. This heuristic can miss neighbors and may mix approximate and refined scores within **the same source version**. Exact vector mode scores all passages. The cache can accelerate both.

Hybrid fuses the leading lexical and vector ranks by adding 1 divided by 40 plus the one-based rank for each list. Its depth is the larger of 24 and twice k. Exact literals and declaration syntax receive bonuses. A rank-fusion result can improve target recovery while differing substantially from the pure vector neighbors.

## Memory policy

The default payload budget is 8 MiB per instance. Half is for float32 vectors. Half holds packed scan data. Set explicit limits on both parts to choose another split.

```sh
liveindex --cache-mib 8 --scan-cache-mib 24 --read-grace-ms 40 serve
liveindex --cache-mib 0 --read-grace-ms 0 serve
```

The first command gives a long-running server 32 MiB of cache payload. The second disables both caches and the optional grace period. Each server opens the default database. Stop one before starting the other if you are comparing memory use.

### Packed scan data

After the first scan the server can retain an ordered prefix of packed blocks up to the byte limit. It fetches the remaining blocks from SQLite on each request. The prefix consists of complete batches. A limit smaller than the first batch can yield zero hits. A cache entry is eligible only for the exact corpus revision **and** rebuild generation on the pinned SQLite snapshot. Another process's edit or rebuild invalidates the cache on the next snapshot. An older in-flight query can hold its old bytes until it completes. An aborted or late fill is never made current. The cache is optional and adds no disk files.

### Full vectors

| Policy | Admission and eviction |
| --- | --- |
| adaptive | Start cold. Promote on reuse. Keep up to four fifths of full-vector slots protected. Demote the oldest protected entry when full and evict from probation |
| lru | Admit computed passage vectors on demand, evict least recently used |
| recompute | Keep no reusable full vectors. Packed codes stay on disk |
| retain | Insert full embeddings at write time and use LRU within the configured limit. A new process starts cold |

The full-vector limit controls **float32 cache payload**. The scan cache has a separate limit. The cache copies rows out of inference batches so a retained row does not keep an entire batch alive. Dictionaries, SQLite pages, model runtime, concurrent queries and temporary arrays cost extra. A library instance or server reuses the cache across queries. Separate CLI invocations do not. The optional CLIP page vectors persist in the database as float16 and do not enter the text cache.

### Scheduling

Queries and background work share one encoder per index instance. A writer or rebuilder can give already active searches up to 40 ms before it starts encoding, once per operation, outside its write transaction. The wait ends when those searches clear or the time budget expires. An update that only deletes sources skips this wait. Between batches, queued foreground requests have priority. After eight foreground batches with a background waiter, a background batch gets a turn. An ongoing encoder call cannot be preempted. Neither this policy nor the cache is shared across processes. The [separate scheduling experiment](../benchmarks/INTERACTIVE.md) includes the no-grace control.

## Interruption, rebuilding and reclamation

Rebuilding stages fresh codes in a temporary file in the database directory. Publication checks the original revision, replaces the blocks and rebuilds FTS inside one transaction. A superseded rebuild raises `Conflict`. An exception rolls back its work. With a visual index, the page vectors are already stored independently of the text codes. Rebuilding text leaves those page records unchanged. Rescan with `--force` to re-extract media.

Deletes free space for reuse immediately after commit. `compact` merges lexical segments, runs VACUUM and requests a truncating checkpoint. Long-lived reads can pin old log frames. A busy result means some space is still held. Finish those reads and run compaction again. VACUUM can need substantial temporary disk capacity. There is no secure-erasure guarantee for storage devices, filesystem snapshots or backups.

If a write fails because storage is full, stop new ingestion, free space outside the index, reopen it and run `liveindex check --deep` before retrying. Check `liveindex status` for incomplete scans and repeat the affected sync. Avoid deleting journal files to make room. [The pressure tests](../tests/test_storage_pressure.py) cap database growth with SQLite's [page limit](https://www.sqlite.org/pragma.html#pragma_max_page_count) and inject a short write followed by a no-space error while staging a rebuild.

Use one local filesystem. Do not copy or replace a live database underneath open clients. Use SQLite's backup API for online backups, or stop all clients first. Keep the WAL, SHM and any writer coordination file with the database. Use a [SQLite build with the WAL-reset race fixed](https://sqlite.org/wal.html#the_wal_reset_bug), such as 3.51.3 or later. On older versions LiveIndex also serializes its own ordinary writer and checkpoint operations using an advisory lock. Other programs are outside this lock.

## Recovery drill

After installing the package, run `python examples/interrupt.py`. The demo creates an isolated file, deletes a source, then interrupts an unpublished reintroduction and an unpublished rebuild. It reduces the page cache and forces extra uncommitted pages into the WAL, checks an independent reader and kills the writer with SIGKILL. It reopens the file, checks physical integrity, lexical postings, vector consistency, the deleted key and the next write. It does not simulate power loss or failing storage hardware.

For a real index, reopen it normally and run `liveindex check --deep`. Check for gaps before trusting the collection. Retry a failed scan on its original root. Reserve `rebuild` for a readable database whose stored texts are authoritative. Recreate a physically damaged database in a fresh path from a backup or the original files.


For a multi-process check, run `python tools/concurrency.py`. Three readers pin a warm snapshot, a maintenance worker stages a superseded rebuild, and the main process commits replacements and deletions. The program checks every returned edition, digest, position and current set across six query modes. It then rebuilds and compacts after the readers exit. A successful final deep check covers regenerated text vectors, lexical postings and source ownership.
