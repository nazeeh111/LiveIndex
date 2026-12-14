# Local search guide

Install the base package from a checkout with `python -m pip install .`. It needs NumPy, Python 3.11+ and SQLite with FTS5. Use a current SQLite with the [WAL-reset fix](https://sqlite.org/wal.html#the_wal_reset_bug). A local APFS or Linux filesystem is appropriate. Keep a live database and its side files together, outside the scanned tree when possible.

## Choose the collection

Global options precede the subcommand. All commands using the same database share the same source history. The cache is local to the running process.

```sh
liveindex --db .liveindex/notes.db --bits 8 sync ./examples
liveindex --db .liveindex/notes.db status
liveindex --db .liveindex/notes.db watch ./examples --interval 10 --batch 32
```

A scan walks the chosen root and hashes file bytes. It skips unchanged complete sources and retries sources with issues. `--force` repeats extraction. The default batch size is 64 files. Each completed batch has its own revision. Partial scans remain visible in the gap list. A clean final batch publishes removals and clears the root warning. When a traversal fails, missing files stay indexed until a complete retry. If the whole directory is missing, the command reports the failure. `detach PATH` explicitly removes an entire root from the index, including a missing root. Nested roots in the same database are rejected.

Watch uses polling. A file change reaches the index after a successful scan and commit, which can take longer than the requested interval. For an immediate logical deletion call `delete KEY`. Scans can add that key again if the original file is still present. None of these commands edits the original files.

Default coverage includes UTF-8 text, Markdown, code, tabular files, JSON, notebook cell sources, PDF and common images. The extension list and exclusions are in [ingest.py](../liveindex/ingest.py). The default file limit is 32 MiB. The library's `sync(..., limit=...)` takes bytes. Larger, unreadable, malformed and unsupported-by-the-installed-extractor inputs are recorded as gaps when they have a recognized extension. An unreadable changed file replaces its old indexed content with a gap. A failed encoder batch keeps its last coherent data and reports an incomplete scan.

Hidden entries, symlinks, common dependency and build directories, environment files and unrecognized extensions are intentionally skipped. The skipped count is not a list of every excluded descendant. The scanner does not interpret repository ignore rules. Use a dedicated directory containing only material you intend to index. Name filters cannot identify every secret.

## Sentence embeddings

Choose a fresh database when changing the model or code width. A model identity mismatch is an error. The portable encoder requires no setup. On macOS, `liveindex --db apple.db --encoder apple sync ./examples` uses the local English sentence model when available. The first use compiles the supplied Swift bridge with Apple's command line tools. The same bridge can perform OCR.

For MiniLM, stage the two assets explicitly on a connected machine, then copy the directory if needed. The helper needs curl, checks SHA-256 and refuses mismatched existing files. Inference is local CPU ONNX, with 256-token truncation and masked mean pooling. The pinned model and tokenizer total 90,871,461 bytes.

```sh
python -m pip install '.[neural]'
python -m liveindex.minilm .liveindex/models/minilm
liveindex --db words.db --model .liveindex/models/minilm sync ./examples
liveindex --db words.db --model .liveindex/models/minilm search "lost updates" --mode semantic
```

Use the same `--model` argument when reopening the database. `--encoder-batch N` sets how many inputs can be processed without yielding to a waiting request, from 1 to 32. It is separate from the number of files in a sync commit. The [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) documents the model and Apache 2.0 terms. A large passage may be truncated by the model even though its complete text is searchable lexically.

## Documents and images

```sh
python -m pip install '.[documents]'
liveindex --db manuals.db sync ./liveindex/sample
liveindex --db manuals.db serve
```

Install the documents extra for portable PDF rendering and page previews. On macOS the default extractor uses PDFKit and Vision. On Linux, install the Tesseract CLI with English data or use the optional Node backend below. The portable extractor reads the PDF text layer and also runs OCR on rendered pages, including mixed pages. It keeps image text boxes and native text independently. The same words may appear twice. Poor scan quality, handwriting, unusual layouts, rotations and language differences can cause missed or inaccurate matches.

For a portable fallback with Node 22+, explicitly stage the [Tesseract.js core](https://github.com/naptha/tesseract.js-core) and [English data](https://github.com/tesseract-ocr/tessdata_fast). Both have Apache 2.0 licenses. The following commands use the verified assets instead of macOS Vision or a system Tesseract executable.

```sh
python -m liveindex.ocr .liveindex/models/ocr
export LIVEINDEX_OCR_DIR="$PWD/.liveindex/models/ocr"
liveindex --db manuals.db sync ./liveindex/sample --force
liveindex --db manuals.db search "Clock drift" --mode literal
```

**Search page pixels.** For photos, graphics and pages with little text, enable the separate CLIP space when creating an index. Store the weights in a different directory from MiniLM. The CLI uses the same `--vision` directory for every command on that database.

```sh
python -m pip install '.[neural,documents]'
python -m liveindex.clip .liveindex/models/clip
liveindex --db pages.db --vision .liveindex/models/clip sync ./liveindex/sample
liveindex --db pages.db --vision .liveindex/models/clip search "a line chart" --mode visual
```

Visual search compares a text query with full-page images. It uses the [quantized CLIP conversion](https://huggingface.co/Xenova/clip-vit-base-patch32) of [OpenAI CLIP](https://github.com/openai/CLIP). Each page is letterboxed into a 224-pixel square. It stores a 512-dimensional float16 vector, 1,024 bytes per page before metadata. It can find a whole page even if OCR yielded no words. Such a page still has a text coverage warning. Visual scores have a different meaning from sentence scores. No geometric object localization is inferred. For a specific line on a scan, use the OCR hit and its bounding box.

## Search modes

| Mode | What you get |
| --- | --- |
| `hybrid` | Default. Reciprocal-rank fusion of lexical and vector matches with literal and definition bonuses |
| `identifier` | Case-sensitive whole identifier with punctuation checked against source text after FTS candidate lookup |
| `literal` | Case-sensitive substring, including across adjacent chunks in one text source. Scans the text |
| `lexical` | FTS5 BM25 over up to 32 distinct terms, joined with OR. Input is treated as data |
| `semantic` | Packed cosine candidates with selective full-vector scoring |
| `exact` | Exhaustive full-vector cosine reference. Potentially expensive |
| `visual` | Exhaustive similarity against stored page vectors in an opt-in visual index |

Search returns passages. Identifier search checks adjacent chunks on the same line and page, so a split symbol is located at its first character. It never joins separate OCR boxes. Use literal mode for arbitrary substrings. A substring hit reports the first matching position in that passage. A semantic hit with no matching words starts at the passage anchor. A weakly related passage can still rank in the top k. A nonempty vector result does not prove that a term occurred.

```sh
liveindex --db notes.db put note-1 "Measure the harbor reference"
liveindex --db notes.db search "harbor" -k 5 --json
liveindex --db notes.db delete note-1
liveindex --db notes.db check --deep
liveindex --db notes.db rebuild
liveindex --db notes.db compact
```

Use global `--cache-mib`, `--scan-cache-mib`, `--policy` and `--read-grace-ms` before the command. The default 8 MiB payload allowance splits evenly between full vectors and packed scan data. Specifying only `--cache-mib` gives you a full-vector budget with no extra scan cache. For a larger long-running service try `liveindex --cache-mib 8 --scan-cache-mib 24 serve`. The scheduling grace defaults to 40 ms. It applies only within an instance, such as the workbench processing a sync and a search concurrently.

Use `--refine N` after `search` to rerank the top N packed candidates, at least k in semantic mode or the fusion depth in hybrid mode. Zero disables refinement. An unset value uses the automatic policy. See [the storage guide](storage.md).

### Locate a quotation across passages

Install from this checkout with `python -m pip install .` for this example.
The v0.1.0 download predates these literal search fixes.

Use `--mode literal` for an exact phrase, including punctuation and line breaks.
In the workbench, choose **Literal** to keep leading and trailing spaces.
For example, ` == ` matches `a == b` and skips `a==b`. A blank input clears
the results. Use the CLI or Python for a multiline quotation.

One hit represents the **first match starting in a passage**. A long quotation
can end several passages later. Overlapping matches in different starting
passages each get a result. Increasing `k` reveals more matching passages in
source order.

This local example repeats the same 1,102-character quotation four times.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from liveindex import Index

with TemporaryDirectory() as folder:
    db = Index(Path(folder) / "quotes.db")
    quote = "α" + "b" * 1100 + "ω"
    db.put("log", "x" * 1500 + ("-" + quote) * 4)
    result = db.search(quote, mode="literal")
    print([hit.column for hit in result.hits])  # [1502, 2605, 3708, 4811]
    assert all(hit.text[hit.start:hit.end] == quote for hit in result.hits)
```

Use the returned query revision with each chunk locator. After an edit, run
the query again before reopening a hit. The scanner joins only contiguous
text in the same source and page. It carries a short suffix and its passage
boundaries across rows. It cannot join separate OCR boxes, omitted text or
different pages.

## Workbench

`liveindex serve` prints a private session URL on an ephemeral loopback port. Use `serve --port 8765` to select one. `--write` permits note changes, compaction and rebuild. To allow the workbench to trigger a scan, add `--collection PATH` to the server command and choose **Index details → Sync files**. Opening the server alone does not scan that directory.

Use **/** to focus search, arrow keys outside the input to move through results, Enter to open a selection, and Escape to leave a preview on a phone. Grouping shows the best result for each source among the top 30 passages. Use the arrows in the source pane for the other passages in that group. Copy a file position or save a verified copy. If the file changes, run sync before opening it again.

Exit status 0 indicates success. A one-shot sync returns 2 for reported gaps. Invalid arguments also use the parser's status 2. Other handled errors return 1 and an interrupted CLI operation returns 130. The workbench exits normally on Ctrl-C.
