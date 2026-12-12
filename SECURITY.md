# Security and privacy

LiveIndex is a local application for one trusted user. A collection can contain source text, original file paths, hashes, OCR output, page vectors and notes. The SQLite database, its WAL, temporary files and backups can reveal this material. The application creates new database files with owner-only permissions on supported systems. It does not encrypt them or change the permissions of an existing database.

## Operating boundaries

* Put the database under a private directory on a local filesystem. Keep the original files, database, backups and staged models under your control. Deletion removes results from subsequent snapshots. Compaction can release disk space but cannot ensure erasure from a filesystem, backup or an earlier reader.
* Choose a collection directory deliberately. The [scanner](liveindex/ingest.py) excludes hidden entries, symlinks, some sensitive names and some common build directories. It does not apply repository ignore rules or recognize every secret. Keep sensitive material outside the directory. Treat exported results, gap messages and quickfix lists as private.
* Use trusted inputs. Python extensions and custom encoders run locally with your privileges. PDF, notebook, image and OCR parsers may process complex or expensive content. The file size limit does not bound decoded size, page count or processing time.
* Keep the workbench URL and its random session key private. The browser and API use the loopback address and the key grants access to search, source text and downloads. Keep write mode off unless you intend to change notes, sync a collection or perform maintenance. Close the server to invalidate its key. Do not publish the port through a reverse proxy, tunnel or shared environment.
* The optional LEANN backend serves embedding requests over a local ZeroMQ endpoint. Use that adapter only on a trusted machine. Benchmark adapters and generated graphs are research tools. LiveIndex's transaction and authentication guarantees apply to the main index and workbench.
* Model download commands contact upstream hosts explicitly and check pinned hashes. Searches use files already on the machine. Pin your dependencies and review third-party terms before redistributing any data or models.

## Reporting a problem

For a suspected vulnerability, request a private contact method through a [minimal GitHub issue](https://github.com/nazeeh111/LiveIndex/issues/new). Include the affected release and component. Leave technical details, private files, paths, indexes, search history, tokens and reproduction data out of the public issue. Share a synthetic example privately once a maintainer has established a channel.
