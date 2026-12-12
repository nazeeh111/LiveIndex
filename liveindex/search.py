"""Revision-consistent lexical, identifier, approximate, and exact search."""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict

from .models import Hit, Results
from .storage import Storage, groups, slots

MODES = ("hybrid", "semantic", "lexical", "literal", "exact")


def _lexical(db, query, limit):
    # Query text is data, never FTS syntax. Unicode61 splits underscores too.
    tokens = list(dict.fromkeys(re.findall(r"[^\W_]+", query, re.UNICODE)))[:32]
    if not tokens:
        return []
    expression = " OR ".join(f'"{token}"' for token in tokens)
    return [
        (cid, -rank)
        for cid, rank in db.execute(
            "SELECT rowid,rank FROM words WHERE words MATCH ? ORDER BY rank, rowid LIMIT ?",
            (expression, limit),
        )
    ]


def _rows(db, ids):
    found = {}
    for batch in groups(list(ids)):
        rows = db.execute(
            f"""SELECT id,key,digest,kind,at,line,col,page,box,body,root
            FROM chunks JOIN sources USING(key) WHERE id IN ({slots(batch)})""",
            batch,
        )
        found.update((row[0], row[1:]) for row in rows)
    return found


def _hit(cid, row, score, query):
    key, digest, kind, at, line, col, page, box, body, root = row
    start = body.find(query)
    if start >= 0:
        end = start + len(query)
    else:
        match = re.search(re.escape(query), body, re.IGNORECASE)
        start, end = match.span() if match else (0, 0)
    prefix = body[:start]
    line += prefix.count("\n")
    if "\n" in prefix:
        col = len(prefix) - prefix.rfind("\n")
    else:
        col += len(prefix)
    return Hit(
        key,
        digest,
        kind,
        at,
        cid,
        body,
        float(score),
        line,
        col,
        page,
        tuple(json.loads(box)) if box else None,
        start,
        end,
        root,
    )


class Index(Storage):
    def _rerank(self, revision, query, rows):
        scores, missing = [], []
        for key in rows:
            value = self.cache.get(revision, key)
            if value is None:
                missing.append(key)
            else:
                scores.append((key, float(query @ value)))
        for batch in groups(missing, 32):
            vectors = self._encode([rows[k][-2] for k in batch], "rerank")
            for key, value in zip(batch, vectors, strict=True):
                self.cache.put(revision, key, value)
                scores.append((key, float(query @ value)))
        return sorted(scores, key=lambda x: (-x[1], x[0]))

    def _exact(self, db, revision, query, k):
        best = []
        cur = db.execute("SELECT id,body FROM chunks ORDER BY id")
        while batch := cur.fetchmany(256):
            best.extend(self._rerank(revision, query, {i: (text, None) for i, text in batch}))
            best.sort(key=lambda x: (-x[1], x[0]))
            del best[k:]
        return best

    def search(
        self, query: str, *, k: int = 10, mode: str = "hybrid", refine: int | None = None
    ) -> Results:
        """Pin a read transaction before encoding. Set refine=0 for packed scores only."""
        begin = time.perf_counter()
        if not isinstance(query, str) or not query.strip() or "\x00" in query or len(query) > 4096:
            raise ValueError("Query must have 1..4096 characters and no NULs")
        if (
            mode not in MODES
            or not 1 <= k <= 1000
            or (refine is not None and not 0 <= refine <= 10000)
        ):
            raise ValueError("Invalid search mode, k (1..1000) or refine (0..10000)")
        depth = max(2 * k, 24) if mode == "hybrid" else k
        if refine is None:
            refine = 2 * depth
        with self._snapshot() as (db, revision):
            gaps = db.execute("SELECT count(*) FROM sources WHERE issue IS NOT NULL").fetchone()[0]
            rows = {}
            if mode == "literal":
                scores = [
                    (cid, 1.0)
                    for (cid,) in db.execute(
                        "SELECT id FROM chunks WHERE instr(body,?)>0 ORDER BY id LIMIT ?",
                        (query, k),
                    )
                ]
            elif mode == "lexical":
                scores = _lexical(db, query, k)
            else:
                vector = self._encode([query], "query")[0]
                if mode == "exact":
                    scores = self._exact(db, revision, vector, k)
                else:
                    scores = self.codec.rank(
                        db.execute("SELECT data FROM blocks ORDER BY slot"),
                        vector,
                        max(depth, refine),
                    )
                    if refine:
                        rows = _rows(db, [cid for cid, _ in scores])
                        scores = self._rerank(revision, vector, rows)
                    if mode == "hybrid":
                        words = _lexical(db, query, depth)
                        fused = defaultdict(float)
                        for ranking in (scores, words):
                            for rank, (cid, _) in enumerate(ranking[:depth], 1):
                                fused[cid] += 1.0 / (40 + rank)
                        rows.update(_rows(db, fused.keys() - rows.keys()))
                        for cid in fused:
                            if query in rows[cid][-2]:
                                fused[cid] += 0.05
                        scores = sorted(fused.items(), key=lambda x: (-x[1], x[0]))
            rows.update(_rows(db, [cid for cid, _ in scores[:k] if cid not in rows]))
            hits = tuple(_hit(cid, rows[cid], score, query) for cid, score in scores[:k])
        return Results(revision, gaps, hits, (time.perf_counter() - begin) * 1000)
