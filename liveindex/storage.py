"""SQLite owns all persistent state. No search-side generation files to publish."""

from __future__ import annotations

import fcntl
import json
import math
import os
import sqlite3
import tempfile
import time
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Condition

import numpy as np

from .encoders import Encoder, Portable, normalized
from .models import Conflict, Source
from .vectors import Codec, ScanCache, VectorCache

_FORMAT = 3
_MAGIC = 0x4C495658
_UPGRADE = [
    "CREATE TABLE identity (token BLOB PRIMARY KEY NOT NULL)",
    "INSERT INTO identity VALUES(randomblob(16))",
    "CREATE TABLE incomplete (root TEXT PRIMARY KEY, issue TEXT NOT NULL)",
]
_SPLITS = "CREATE INDEX IF NOT EXISTS split_lines ON chunks(key,id) WHERE col>1 AND box IS NULL"
_SCHEMA = [
    *_UPGRADE,
    """CREATE TABLE state (
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),
      revision INTEGER NOT NULL, generation INTEGER NOT NULL,
      fingerprint TEXT NOT NULL, dimensions INTEGER NOT NULL, bits INTEGER NOT NULL)""",
    """CREATE TABLE sources (
      key TEXT PRIMARY KEY, root TEXT, digest TEXT NOT NULL, size INTEGER NOT NULL,
      kind TEXT NOT NULL, issue TEXT, at INTEGER NOT NULL, signature BLOB NOT NULL)""",
    "CREATE INDEX by_root ON sources(root)",
    "CREATE INDEX gaps ON sources(key) WHERE issue IS NOT NULL",
    """CREATE TABLE chunks (
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL REFERENCES sources(key)
      ON DELETE CASCADE, line INTEGER NOT NULL, col INTEGER NOT NULL, page INTEGER,
      box TEXT, body TEXT NOT NULL)""",
    "CREATE INDEX by_source ON chunks(key)",
    _SPLITS,
    """CREATE VIRTUAL TABLE words USING fts5(body, content='chunks', content_rowid='id',
          tokenize='unicode61 remove_diacritics 2')""",
    """CREATE TRIGGER add_word AFTER INSERT ON chunks BEGIN
      INSERT INTO words(rowid,body) VALUES(new.id,new.body); END""",
    """CREATE TRIGGER remove_word AFTER DELETE ON chunks BEGIN
      INSERT INTO words(words,rowid,body) VALUES('delete',old.id,old.body); END""",
    "CREATE TABLE blocks (slot INTEGER PRIMARY KEY, data BLOB NOT NULL)",
]


def groups(values, n=512):
    for start in range(0, len(values), n):
        yield values[start : start + n]


def slots(values):
    return ",".join("?" for _ in values)


def _signature(source):
    value = (
        source.root,
        source.digest,
        source.size,
        source.kind,
        source.issue,
        [(p.line, p.column, p.page, p.box, p.text) for p in source.parts],
    )
    digest = sha256(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())
    for region in source.regions:
        digest.update(json.dumps((region.page, region.box, region.model)).encode())
        digest.update(region.vector)
    return digest.digest()


class Storage:
    def __init__(
        self,
        path,
        *,
        encoder: Encoder | None = None,
        bits: int | None = None,
        cache_bytes: int | None = None,
        scan_cache_bytes: int | None = None,
        read_grace_ms: float = 40,
        encoder_batch_size: int | None = None,
        policy: str = "adaptive",
        timeout: float = 5,
        reuse_unchanged: bool = True,
    ):
        self.path = Path(path).absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._model_key = None
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Use a finite nonnegative timeout")
        self.timeout = timeout
        self.reuse_unchanged = reuse_unchanged
        self.reused = 0
        self.encoder = encoder if encoder is not None else Portable()
        if encoder_batch_size is None:
            encoder_batch_size = getattr(self.encoder, "preferred_batch_size", 32)
        if type(encoder_batch_size) is not int or not 1 <= encoder_batch_size <= 32:
            raise ValueError("Use an encoder batch size in 1..32")
        self.encoder_batch_size = encoder_batch_size
        self._available = Condition()
        # With no options, use the measured 8 MiB split. An explicit full-vector
        # limit never silently opts callers into an additional packed cache.
        if scan_cache_bytes is None:
            scan_cache_bytes = 4 * 1024**2 if cache_bytes is None else 0
        if cache_bytes is None:
            cache_bytes = 4 * 1024**2
        if not math.isfinite(read_grace_ms) or not 0 <= read_grace_ms <= 1000:
            raise ValueError("Read grace must be 0..1000 milliseconds")
        if type(scan_cache_bytes) is not int or scan_cache_bytes < 0:
            raise ValueError("Scan cache budget must be a nonnegative integer")
        self.read_grace_ms = read_grace_ms
        self._searching = 0
        self._background = self._burst = 0
        self._busy = False
        self._foreground = 0
        self._counts = {"query": 0, "rerank": 0, "write": 0, "maintenance": 0}
        self.cache = VectorCache(self.encoder.dimensions, cache_bytes, policy)
        if bits is not None:
            Codec(self.encoder.dimensions, bits)
        self._identity = None
        # Preserve permissions on existing indexes. New source replicas are private.
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        deadline = time.monotonic() + timeout
        while True:
            try:
                self._initialize(bits, max(0, deadline - time.monotonic()))
                break
            except sqlite3.OperationalError as exc:
                # A concurrent first open can make PRAGMA journal_mode=WAL
                # return SQLITE_BUSY without invoking SQLite's busy handler.
                code = getattr(exc, "sqlite_errorcode", 0) & 255
                remaining = deadline - time.monotonic()
                if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or remaining <= 0:
                    raise
                time.sleep(min(0.01, remaining))
        self.scans = ScanCache(scan_cache_bytes, self.codec.block_size)

    def _initialize(self, bits, timeout):
        with self._connection(timeout=timeout) as db:
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if app == 0:
                if (
                    db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                    and db.execute("PRAGMA application_id").fetchone()[0] != _MAGIC
                ):
                    raise ValueError("Refusing to modify another SQLite database")
                if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                    raise RuntimeError("LiveIndex requires a local filesystem with WAL support")
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    codec = Codec(self.encoder.dimensions, bits or 8)
                    for statement in _SCHEMA:
                        db.execute(statement)
                    db.execute(f"PRAGMA application_id={_MAGIC}")
                    db.execute(f"PRAGMA user_version={_FORMAT}")
                    db.execute(
                        "INSERT INTO state VALUES(1,0,0,?,?,?)",
                        (self.encoder.fingerprint, codec.dimensions, codec.bits),
                    )
                db.commit()
            if db.execute("PRAGMA application_id").fetchone()[0] != _MAGIC or db.execute(
                "PRAGMA user_version"
            ).fetchone()[0] not in (1, 2, _FORMAT):
                raise ValueError("Unknown database or index format")
            name, dim, stored_bits = db.execute(
                "SELECT fingerprint,dimensions,bits FROM state"
            ).fetchone()
            if (name, dim) != (self.encoder.fingerprint, self.encoder.dimensions):
                raise ValueError(f"Encoder mismatch. This index needs {name} ({dim} dimensions)")
            if bits is not None and bits != stored_bits:
                raise ValueError(f"Index uses {stored_bits}-bit codes")
            self.codec = Codec(dim, stored_bits)
            if db.execute("PRAGMA user_version").fetchone()[0] < _FORMAT:
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 1:
                    for statement in _UPGRADE:
                        db.execute(statement)
                if version in (1, 2):
                    db.execute(_SPLITS)
                    db.execute(f"PRAGMA user_version={_FORMAT}")
                db.commit()
            self._identity = db.execute("SELECT token FROM identity").fetchone()
            self._file = self.path.stat()
            self._model_key = (name, dim)

    @contextmanager
    def _write_gate(self):
        """Exclude overlapping explicit checkpoints and writers on older SQLite builds.

        Use a separate, never-renamed inode. Locking a second handle to the database
        itself would interfere with SQLite's POSIX record locks.
        """
        if sqlite3.sqlite_version_info >= (3, 51, 3) or sqlite3.sqlite_version_info in {
            (3, 44, 6),
            (3, 50, 7),
        }:
            yield
            return
        path = str(self.path.resolve()) + "-writer"
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            deadline = time.monotonic() + self.timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as exc:
                    if time.monotonic() >= deadline:
                        raise sqlite3.OperationalError("LiveIndex writer timeout") from exc
                    time.sleep(0.005)
            yield
        finally:
            os.close(fd)

    @contextmanager
    def _writer(self):
        with self._write_gate(), self._connection() as db:
            yield db

    @contextmanager
    def _connection(self, *, timeout=None):
        if self._model_key is not None and self._model_key != (
            self.encoder.fingerprint,
            self.encoder.dimensions,
        ):
            raise ValueError("Encoder identity changed. Reopen the correct index")
        if self._identity is not None and not os.path.samestat(self._file, self.path.stat()):
            raise Conflict("Database replaced. Reopen the index")
        db = sqlite3.connect(
            self.path, timeout=self.timeout if timeout is None else timeout, isolation_level=None
        )
        try:
            if (
                self._identity is not None
                and db.execute("SELECT token FROM identity").fetchone() != self._identity
            ):
                raise Conflict("Database replaced. Reopen the index")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA cache_size=-4096")
            yield db
        finally:
            db.close()  # Also rolls back every incomplete transaction.

    @contextmanager
    def _snapshot(self):
        with self._connection() as db:
            db.execute("BEGIN")
            rev, generation = db.execute("SELECT revision,generation FROM state").fetchone()
            self.cache.advance(rev)
            self.scans.advance((rev, generation))
            yield db, rev

    @contextmanager
    def _searching_now(self):
        with self._available:
            self._searching += 1
        try:
            yield
        finally:
            with self._available:
                self._searching -= 1
                self._available.notify_all()

    def _yield_to_searches(self):
        # At most one grace period per write or rebuild, outside the transaction.
        if self.read_grace_ms:
            with self._available:
                self._available.wait_for(lambda: not self._searching, self.read_grace_ms / 1000)

    @property
    def revision(self):
        with self._snapshot() as (_, rev):
            return rev

    def _encode(self, texts, cause):
        if len(texts) <= self.encoder_batch_size:
            return self._encode_batch(texts, cause)
        result = np.empty((len(texts), self.encoder.dimensions), dtype=np.float32)
        for start in range(0, len(texts), self.encoder_batch_size):
            group = texts[start : start + self.encoder_batch_size]
            result[start : start + len(group)] = self._encode_batch(group, cause)
        return result

    def _encode_batch(self, texts, cause):
        # One inference at a time allows stateful CPU encoders. Yield between write batches.
        foreground = cause in {"query", "rerank"}
        with self._available:
            self._foreground += foreground
            self._background += not foreground
            try:
                # Under continuous queries reserve a turn for pending writes
                # after eight foreground batches. No active encoding is preempted.
                self._available.wait_for(
                    lambda: (
                        not self._busy
                        and (
                            not (self._foreground and self._background)
                            or foreground == (self._burst < 8)
                        )
                    )
                )
                self._burst = self._burst + 1 if foreground and self._background else 0
                self._busy = True
            finally:
                self._foreground -= foreground
                self._background -= not foreground
        try:
            return normalized(self.encoder, texts)
        finally:
            with self._available:
                self._counts[cause] += len(texts)
                self._busy = False
                self._available.notify_all()

    def _slot(self, cid):
        return (cid - 1) // self.codec.block_size

    def _patch(self, db, removed, batches):
        edits = defaultdict(set)
        for cid in removed:
            edits[self._slot(cid)].add(cid)
        additions = defaultdict(list)
        for records in batches:
            for record in records:
                additions[self._slot(int(record["id"]))].append(record.tobytes())
        for slot in sorted(edits.keys() | additions.keys()):
            row = db.execute("SELECT data FROM blocks WHERE slot=?", (slot,)).fetchone()
            data = row[0] if row else b""
            if slot in edits:
                old = np.frombuffer(data, dtype=self.codec.dtype)
                keep = ~np.isin(old["id"], list(edits[slot]))
                if len(old) - keep.sum() != len(edits[slot]):
                    raise RuntimeError("Missing packed vector. Run rebuild")
                data = old[keep].tobytes()
            data += b"".join(additions[slot])
            if data:
                db.execute("INSERT OR REPLACE INTO blocks VALUES(?,?)", (slot, data))
            else:
                db.execute("DELETE FROM blocks WHERE slot=?", (slot,))

    def _reusable(self, db, changed, replace):
        """Copy codes only for identical encoder inputs in the same old source.

        Never transfer a passage ID or a location. Those are freshly assigned
        in the apply transaction, even when a paragraph merely moved.
        """
        if not self.reuse_unchanged or self.cache.policy == "retain":
            return {}
        reusable = {}
        for source in changed:
            if source.key not in replace or len(source.parts) < 2:
                continue
            wanted = {part.text for part in source.parts}
            old = db.execute("SELECT id,body FROM chunks WHERE key=? ORDER BY id", (source.key,))
            current_slot = None
            for cid, body in old:
                if body not in wanted:
                    continue
                wanted.remove(body)
                slot = self._slot(cid)
                if current_slot != slot:
                    raw = db.execute("SELECT data FROM blocks WHERE slot=?", (slot,)).fetchone()
                    if not raw:
                        raise RuntimeError("Missing packed block. Run rebuild")
                    block = np.frombuffer(raw[0], dtype=self.codec.dtype)
                    current_slot = slot
                i = int(np.searchsorted(block["id"], cid))
                if i >= len(block) or block["id"][i] != cid:
                    raise RuntimeError("Missing packed vector. Run rebuild")
                reusable[(source.key, body)] = block[i].copy()
        return reusable

    def apply(self, sources=(), *, delete=(), expected_revision=None, _scan=None) -> int:
        """Replace whole sources and remove keys in one commit. A no-op keeps the revision."""
        updates = {}
        for source in sources:
            if source.key in updates:
                raise ValueError("Repeated key in one update")
            updates[source.key] = source
        removed_keys = set(delete)
        if removed_keys & updates.keys():
            raise ValueError("A source cannot be deleted and replaced in the same batch")
        keys = list(updates.keys() | removed_keys)
        if any(not isinstance(k, str) or not k or "\0" in k for k in keys):
            raise ValueError("Source keys must be nonempty strings without NULs")
        signatures = {k: _signature(s) for k, s in updates.items()}
        with self._snapshot() as (db, start):
            if expected_revision is not None and expected_revision != start:
                raise Conflict(f"Expected revision {expected_revision}, found {start}")
            existing = {}
            for group in groups(keys):
                existing.update(
                    db.execute(
                        f"SELECT key,signature FROM sources WHERE key IN ({slots(group)})", group
                    )
                )
            changed = [s for k, s in updates.items() if existing.get(k) != signatures[k]]
            replace = (removed_keys | {s.key for s in changed}) & existing.keys()
            scan_changed = False
            if _scan is not None:
                root, issue = _scan
                if expected_revision is None:
                    raise ValueError("Scans must guard their base revision")
                prior = db.execute("SELECT issue FROM incomplete WHERE root=?", (root,)).fetchone()
                scan_changed = (prior[0] if prior else None) != issue
            if not changed and not replace and not scan_changed:
                return start
            reusable = self._reusable(db, changed, replace)
        parts = [(s.key, p) for s in changed for p in s.parts]
        if parts:
            self._yield_to_searches()
        packed, warm = [], []
        reused = 0
        for group in groups(parts, 32):
            if not reusable:
                vectors = self._encode([p.text for _, p in group], "write")
                packed.append(self.codec.pack(vectors))
                if self.cache.policy == "retain" and self.cache.capacity:
                    warm.append(vectors)
                continue
            batch = np.empty(len(group), dtype=self.codec.dtype)
            new = []
            for i, (key, part) in enumerate(group):
                prior = reusable.get((key, part.text))
                if prior is None:
                    new.append(i)
                else:
                    batch[i] = prior
                    reused += 1
            if new:
                batch[new] = self.codec.pack(self._encode([group[i][1].text for i in new], "write"))
            packed.append(batch)
        with self._writer() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT revision FROM state").fetchone()[0]
            if expected_revision is not None and current != expected_revision:
                raise Conflict(f"Expected revision {expected_revision}, found {current}")
            # Another writer may have changed an apparent no-op during encoding.
            if current != start:
                for group in groups(keys):
                    now = dict(
                        db.execute(
                            f"SELECT key,signature FROM sources WHERE key IN ({slots(group)})",
                            group,
                        )
                    )
                    if now != {k: existing[k] for k in group if k in existing}:
                        raise Conflict("A source changed while encoding. Read it again")
            rev = current + 1
            removed = []
            for group in groups(sorted(replace)):
                removed.extend(
                    r[0]
                    for r in db.execute(
                        f"SELECT id FROM chunks WHERE key IN ({slots(group)})", group
                    )
                )
                db.execute(f"DELETE FROM sources WHERE key IN ({slots(group)})", group)
            db.executemany(
                "INSERT INTO sources VALUES(?,?,?,?,?,?,?,?)",
                [
                    (s.key, s.root, s.digest, s.size, s.kind, s.issue, rev, signatures[s.key])
                    for s in changed
                ],
            )
            for records, group in zip(packed, groups(parts, 32), strict=True):
                for i, (key, p) in enumerate(group):
                    records["id"][i] = db.execute(
                        "INSERT INTO chunks(key,line,col,page,box,body) VALUES(?,?,?,?,?,?)",
                        (
                            key,
                            p.line,
                            p.column,
                            p.page,
                            json.dumps(p.box) if p.box else None,
                            p.text,
                        ),
                    ).lastrowid
            if scan_changed:
                if issue is None:
                    db.execute("DELETE FROM incomplete WHERE root=?", (root,))
                else:
                    db.execute("INSERT OR REPLACE INTO incomplete VALUES(?,?)", (root, issue))
            self._save_regions(db, changed)
            self._patch(db, removed, packed)
            db.execute("UPDATE state SET revision=?", (rev,))
            self._before_publish(db, "update")
            db.commit()
            self.cache.advance(rev, removed)
            self.scans.advance((rev, -1))
            self.reused += reused
            for records, vectors in zip(packed, warm):
                for cid, vec in zip(records["id"], vectors, strict=True):
                    self.cache.put(rev, int(cid), vec)
            return rev

    def _save_regions(self, db, changed):
        if any(source.regions for source in changed):
            raise ValueError("Visual regions require a matching visual index")

    @staticmethod
    def _locate(db, chunk):
        return db.execute(
            """SELECT key,root,kind,digest,at,page,box,line,col,body
          FROM chunks JOIN sources USING(key) WHERE id=?""",
            (chunk,),
        ).fetchone()

    def _visual_status(self, db):
        return {}

    def _check_regions(self, db):
        """An optional visual index validates its own region table."""

    def _before_publish(self, db, operation):
        """Instrumentation point inside an uncommitted transaction."""

    def put(self, key: str, text: str, **kwargs):
        return self.apply([Source.text(key, text)], **kwargs)

    def delete(self, *keys: str, **kwargs):
        return self.apply(delete=keys, **kwargs)

    def rebuild(self):
        """Stage codes in an unlinked file and atomically publish only for the same revision."""
        self._yield_to_searches()
        with tempfile.TemporaryFile(dir=self.path.parent) as stage:
            with self._snapshot() as (db, revision):
                cur = db.execute("SELECT id,body FROM chunks ORDER BY id")
                while rows := cur.fetchmany(32):
                    codes = self.codec.pack(self._encode([r[1] for r in rows], "maintenance"))
                    codes["id"] = [r[0] for r in rows]
                    stage.write(codes.tobytes())
            stage.seek(0)
            with self._writer() as db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT revision FROM state").fetchone()[0] != revision:
                    raise Conflict("Edits superseded this rebuild")
                db.execute("DELETE FROM blocks")
                while data := stage.read(1024 * self.codec.dtype.itemsize):
                    self._patch(db, [], [np.frombuffer(data, dtype=self.codec.dtype)])
                db.execute("INSERT INTO words(words) VALUES('rebuild')")
                db.execute("UPDATE state SET generation=generation+1")
                generation = db.execute("SELECT generation FROM state").fetchone()[0]
                self._before_publish(db, "rebuild")
                db.commit()
                self.scans.advance((revision, generation))
            return revision

    def compact(self):
        """Repack the current DB. Report a busy checkpoint instead of claiming reclamation."""
        with self._writer() as db:
            db.execute("INSERT INTO words(words) VALUES('optimize')")
            db.execute("VACUUM")
            db.execute("PRAGMA busy_timeout=50")
            busy, total, written = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        return {"busy": bool(busy), "wal_frames": total, "checkpointed": written}

    @staticmethod
    def _gaps(db):
        return [
            {"key": key, "issue": issue}
            for key, issue in db.execute(
                "SELECT key,issue FROM sources WHERE issue IS NOT NULL "
                "UNION ALL SELECT root,issue FROM incomplete ORDER BY 1"
            )
        ]

    def status(self):
        with self._snapshot() as (db, revision):
            sources, size = db.execute(
                "SELECT count(*),coalesce(sum(size),0) FROM sources"
            ).fetchone()
            gaps = self._gaps(db)
            storage = {}
            for suffix in ("", "-wal", "-shm"):
                try:
                    storage[suffix or "database"] = os.stat(str(self.path) + suffix).st_size
                except FileNotFoundError:
                    storage[suffix] = 0
            try:
                storage["-writer"] = os.stat(str(self.path.resolve()) + "-writer").st_size
            except FileNotFoundError:
                pass
            return {
                "revision": revision,
                "generation": db.execute("SELECT generation FROM state").fetchone()[0],
                "sources": sources,
                "source_bytes": size,
                "gaps": gaps,
                "storage": storage,
                "chunks": db.execute("SELECT count(*) FROM chunks").fetchone()[0],
                "code_bytes": db.execute(
                    "SELECT coalesce(sum(length(data)),0) FROM blocks"
                ).fetchone()[0],
                "bits": self.codec.bits,
                "sqlite": sqlite3.sqlite_version,
                "reused": self.reused,
                **self._visual_status(db),
                "encoder": self.encoder.fingerprint,
                "cache": self.cache.stats(),
                "scan_cache": self.scans.stats(),
                "read_grace_ms": self.read_grace_ms,
                "encoder_batch_size": self.encoder_batch_size,
                "encoded": self._counts.copy(),
            }

    def check(self, *, deep=False):
        """Validate the DB, FTS postings, and exact one-to-one mapping to live chunks."""
        with self._writer() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise RuntimeError("SQLite integrity check failed")
            self._check_regions(db)
            db.execute("INSERT INTO words(words, rank) VALUES('integrity-check', 1)")
            cur = db.execute("SELECT id,body FROM chunks ORDER BY id")
            for slot, data in db.execute("SELECT slot,data FROM blocks ORDER BY slot"):
                codes = np.frombuffer(data, dtype=self.codec.dtype)
                rows = cur.fetchmany(len(codes))
                if (
                    not rows
                    or [r[0] for r in rows] != codes["id"].tolist()
                    or any(self._slot(cid) != slot for cid, _ in rows)
                ):
                    raise RuntimeError(f"Vector map mismatch at block {slot}")
                if deep:
                    expected = self.codec.pack(self._encode([r[1] for r in rows], "maintenance"))
                    if not np.array_equal(expected["code"], codes["code"]) or not np.allclose(
                        expected["scale"], codes["scale"]
                    ):
                        raise RuntimeError(f"Embedding mismatch at block {slot}")
            if cur.fetchone():
                raise RuntimeError("Missing vectors")
            return db.execute("SELECT revision FROM state").fetchone()[0]
