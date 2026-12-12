# LEANN backend extension

LiveIndex uses SQLite and packed codes by default. The optional integration exercises the actual [LEANN 0.3.9 HNSW backend](https://github.com/StarTrail-org/LEANN/tree/07796bd7e40f2d5f3a4be9e45adf1f62a68481fd/packages/leann-backend-hnsw). This path is useful for comparing graph size with the cost of recomputing passage vectors. Graph files do not provide the transactional guarantees of the main database.

## What prompted the extension

On 512 SQuAD training paragraphs, six questions replayed twice, a single CPU thread and the portable encoder, the [development profile](results/leann-profile.json) recorded these means. Graph bytes include the graph, ID list and backend metadata. They exclude the common source corpus, model, caches and process memory. Do not use this table for whole-system storage or latency claims.

| Released backend mode | Graph files, bytes | Mean query, ms | Mean passage requests per query |
| --- | ---: | ---: | ---: |
| Stored HNSW | 927,480 | 0.15 | 0 |
| Compact CSR with recomputation | 68,051 | 81.46 | 499.7 |
| Noncompact pruned HNSW | 141,004 | 85.73 | 499.7 |

[Upstream update code](https://github.com/StarTrail-org/LEANN/blob/07796bd7e40f2d5f3a4be9e45adf1f62a68481fd/packages/leann-core/src/leann/api.py#L893-L988) rejects in-place additions to compact HNSW and limits the removal branch there to IVF. In the released [HNSW embedding service](https://github.com/StarTrail-org/LEANN/blob/07796bd7e40f2d5f3a4be9e45adf1f62a68481fd/packages/leann-backend-hnsw/leann_backend_hnsw/hnsw_embedding_server.py) the graph can request vectors or distances for a batch of passage IDs. Repeated passage computation was the measured cost that led to [BoundedEmbeddings](../liveindex/leann.py).

The adapter serves the same two MessagePack requests over a loopback ZeroMQ endpoint. Each graph binds to a tuple of text in native node order. Cached full vectors are keyed by a SHA-256 of that text within one encoder instance. A new generation can reorder node IDs, remove sources or change a passage. Binding invalidates removed inputs and stops older generations from reading or refilling the newer cache. The [second training profile](results/extension-profile.json) records both the control and extension with cache counts. See [the held-out protocol](../benchmarks/PROTOCOL.md) for the paid cache budget and broader comparisons.

## Try a compact graph

Use a separate environment with Python 3.12 on Linux and an available binary wheel. The normal optional extra follows the full upstream dependency graph.

```sh
python -m pip install '.[leann]'
python examples/leann_cache.py
```

For the narrower tested backend path, the measurement environment installs [the pinned runtime dependencies](../benchmarks/requirements.txt) and the two LEANN wheels with `--no-deps`. It supplies its own encoder and omits clients, chat, readers and hosted services. Run this in a dedicated environment. See [reproduction](evaluation.md).

The [example](../examples/leann_cache.py) builds two independent generations, removes a source, changes another, repeats a query and checks reuse. `Graph(directory, matrix, keys, policy, embed)` requires a fresh directory, a contiguous normalized float32 matrix, and one unique single-line string key per row. Use `stored`, `pruned` or `compact`. The latter two require a callback returned by `BoundedEmbeddings.bind(revision, texts)`. Bind monotonically increasing revisions. Keep one cache per immutable encoder. Use a context manager to close the endpoint. Search returns the native key/score pairs in backend order.

These are backend-level files. Keep the source and generation mapping in your application. Do not treat this example as a drop-in project directory for the upstream CLI or as an atomic updater. The benchmark deliberately measures these lifecycle costs. Use only trusted local consumers, since the LEANN wire protocol does not include application authentication.

LEANN is MIT licensed. Its copyright and permission notice appear in [NOTICE](../NOTICE). This distribution contains no copy of the upstream binaries or the model weights.
