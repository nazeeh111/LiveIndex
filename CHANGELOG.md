# LiveIndex changes

## 0.1.0

First public release for Python 3.11+ on macOS and Linux.

* Search exact identifiers, literal strings, lexical matches, sentence embeddings or a fused ranking. Inspect the matched line, notebook cell, PDF page or OCR region. Optionally search page images with CLIP.
* Apply whole-source batches at one SQLite revision. Detect overlapping edits, retry incomplete scans, and check or compact an existing index. A staged rebuild publishes only against its starting revision.
* Store 4-bit or 8-bit text codes. Reuse unchanged passage codes during file edits. Vary full-vector admission, packed scan memory and foreground scheduling.
* Use the Python library, CLI, local HTTP API, offline workbench or Vim quickfix interface. The bundled sample includes a scanned instrument log and saved OCR tied to its digest.
* Try a bounded, generation-aware cache with the optional released LEANN HNSW backend. Reconstruct public workloads, inspect raw events and rerun the [comparisons](docs/evaluation.md).

The current SQLite format is 3. See [existing databases](docs/storage.md#existing-databases) for compatibility and backup guidance. No third-party model weights are bundled.
