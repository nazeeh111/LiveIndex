"""Revision-consistent lexical, identifier, approximate, and exact search."""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections import defaultdict, deque

from .models import Hit, Results
from .storage import Storage, groups, slots

MODES = ("hybrid", "semantic", "lexical", "identifier", "literal", "exact")


def literal_boost(text, query):
    """RRF bonus shared with the hybrid control. Prefer the defining declaration."""
    if query not in text:
        return 0.0
    pattern = (
        r"(?m)^\s*(?:async\s+)?(?:def|fn|function|class|struct|func)\s+" + re.escape(query) + r"\b"
    )
    return 0.1 if re.search(pattern, text) else 0.05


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


def _identifier_continues(db, cid, *, before):
    """A chunk boundary is not an identifier boundary within a source."""
    key, page, box, line, column, body = db.execute(
        "SELECT key,page,box,line,col,body FROM chunks WHERE id=?", (cid,)
    ).fetchone()
    if box:
        return False
    side = "id<? ORDER BY id DESC" if before else "id>? ORDER BY id"
    other = db.execute(
        f"SELECT page,box,line,col,body FROM chunks WHERE key=? AND {side} LIMIT 1",
        (key, cid),
    ).fetchone()
    if not other or other[0] != page or other[1]:
        return False
    earlier, later = (line, column, body), other[2:]
    if before:
        earlier, later = later, earlier
    row, col, text = earlier
    end = (
        row + text.count("\n"),
        len(text) - text.rfind("\n") if "\n" in text else col + len(text),
    )
    ch = text[-1] if before else later[2][0]
    return end == later[:2] and (ch == "_" or ch.isalnum())


def _across_splits(db, query, pattern, known):
    """Find whole identifiers crossing a mid-line cut, including in older indexes.

    The partial split_lines index limits this pass to continuations. Fetch the
    preceding part and at most a query's worth of following text. Never use
    an OCR region, another page or a gap in the source as an adjacent chunk.
    """
    if len(query) < 2:
        return
    for cid, key, page, line, column, body in db.execute(
        "SELECT id,key,page,line,col,body FROM chunks WHERE col>1 AND box IS NULL ORDER BY key,id"
    ):
        prior = db.execute(
            "SELECT id,page,box,line,col,body FROM chunks WHERE key=? AND id<? ORDER BY id DESC LIMIT 1",
            (key, cid),
        ).fetchone()
        if not prior or prior[0] in known or prior[1] != page or prior[2]:
            continue
        anchor, _, _, row, col, text = prior
        end = (
            row + text.count("\n"),
            len(text) - text.rfind("\n") if "\n" in text else col + len(text),
        )
        if end != (line, column):
            continue
        right = body
        if len(right) < len(query) and "\n" not in right:
            for next_page, box, n, c, more in db.execute(
                "SELECT page,box,line,col,body FROM chunks WHERE key=? AND id>? ORDER BY id",
                (key, cid),
            ):
                if box or next_page != page or (n, c) != (line, column + len(right)):
                    break
                right += more
                if len(right) >= len(query) or "\n" in more:
                    break
        joined = text + right
        match = pattern.search(joined, max(0, len(text) - len(query) + 1))
        if match and match.start() < len(text):
            if not match.start() and _identifier_continues(db, anchor, before=True):
                continue
            yield anchor, joined, match.span()


def _identifier(db, query, k):
    # FTS5 narrows the search. Verify punctuation, case and identifier boundaries
    # against the exact source, retaining the first valid occurrence in a passage.
    tokens = re.findall(r"[^\W_]+", query, re.UNICODE)
    if not tokens:
        raise ValueError("Identifier needs a letter or digit. Use literal for punctuation")
    expression = '"' + " ".join(tokens) + '"'
    pattern = re.compile(r"(?<!\w)" + re.escape(query) + r"(?!\w)")
    found = []
    spans = {}
    for cid, body, rank in db.execute(
        "SELECT rowid,body,rank FROM words WHERE words MATCH ? ORDER BY rank,rowid", (expression,)
    ):
        for match in pattern.finditer(body):
            if match.start() == 0 and _identifier_continues(db, cid, before=True):
                continue
            if match.end() == len(body) and _identifier_continues(db, cid, before=False):
                continue
            found.append((cid, -rank))
            spans[cid] = match.span()
            break
        if len(found) == k:
            break
    extra = {}
    if len(found) < k:
        for anchor, body, span in _across_splits(db, query, pattern, spans):
            record = _rows(db, [anchor])[anchor]
            extra[anchor] = (*record[:-2], body, record[-1])
            spans[anchor] = span
            found.append((anchor, 0.0))
            if len(found) == k:
                break
    return found, spans, extra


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


def _fold(word):
    return "".join(
        ch for ch in unicodedata.normalize("NFD", word.casefold()) if not unicodedata.combining(ch)
    )


def _term_span(body, query):
    # Prefer the complete phrase when it aligns with the FTS token edges.
    # In particular, keep both halves of a snake_case symbol together.
    match = re.search(r"(?<![^\W_])" + re.escape(query) + r"(?![^\W_])", body, re.IGNORECASE)
    if match:
        return match.span()
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query)))[:32]
    tokens = {_fold(t) for t in terms}
    for match in re.finditer(r"[^\W_]+", body):
        if _fold(match.group()) in tokens:
            return match.span()
    return 0, 0


def _literal(db, query, k):
    # Only starts in the last len(query) - 1 characters can complete later.
    # Retain their passage boundaries too. One suffix can span many passages.
    scores, rows = [], {}
    anchors = deque()
    previous = None
    offset, tail = 0, ""
    overlap = len(query) - 1
    for cid, key, digest, kind, at, line, col, page, box, body, root in db.execute(
        """SELECT id,key,digest,kind,at,line,col,page,box,body,root
        FROM chunks JOIN sources USING(key) ORDER BY key,id"""
    ):
        if box or (key, page, line, col) != previous:
            anchors.clear()
            offset, tail = 0, ""

        base = offset - len(tail)
        offset += len(body)
        anchors.append((offset, cid, line, col, body))
        combined = tail + body
        start = combined.find(query)
        while start >= 0:
            while anchors[0][0] <= base + start:
                anchors.popleft()
            stop, owner, first_line, first_col, passage = anchors[0]
            if owner not in rows:
                # Keep character offsets relative to the actual starting chunk.
                # Include just enough following text to highlight a spanning hit.
                if owner != cid:
                    passage += combined[stop - base : start + len(query)]
                scores.append((owner, 1.0))
                rows[owner] = (
                    key,
                    digest,
                    kind,
                    at,
                    first_line,
                    first_col,
                    page,
                    box,
                    passage,
                    root,
                )
                if len(scores) == k:
                    return scores, rows
            # One hit per starting passage. Advancing to the end of the match
            # would miss overlapping occurrences that start in another passage.
            start = combined.find(query, stop - base)

        tail = combined[-overlap:] if overlap else ""
        while anchors and anchors[0][0] <= offset - len(tail):
            anchors.popleft()
        previous = (
            None
            if box
            else (
                key,
                page,
                line + body.count("\n"),
                len(body) - body.rfind("\n") if "\n" in body else col + len(body),
            )
        )
    return scores, rows


def _hit(cid, row, score, query, span=None):
    key, digest, kind, at, line, col, page, box, body, root = row
    start = body.find(query)
    if span is not None:
        start, end = span
    elif start >= 0:
        end = start + len(query)
    else:
        match = re.search(re.escape(query), body, re.IGNORECASE)
        start, end = match.span() if match else _term_span(body, query)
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
        with self._searching_now(), self._snapshot() as (db, revision):
            gaps = db.execute(
                "SELECT (SELECT count(*) FROM sources WHERE issue IS NOT NULL) + (SELECT count(*) FROM incomplete)"
            ).fetchone()[0]
            rows = {}
            spans = {}
            if mode == "identifier":
                scores, spans, rows = _identifier(db, query, k)
            elif mode == "literal":
                scores, rows = _literal(db, query, k)
            elif mode == "lexical":
                scores = _lexical(db, query, k)
            else:
                vector = self._encode([query], "query")[0]
                if mode == "exact":
                    scores = self._exact(db, revision, vector, k)
                else:
                    # A per-vector quantization step estimates uncertainty in the
                    # inner product. Revisit neighbors close to the membership boundary.
                    # This is a calibrated heuristic, not a certified error bound.
                    limit = (
                        depth + (128 if self.codec.bits == 4 else 48)
                        if refine is None
                        else max(depth, refine)
                    )
                    packed = self.codec.rank(self.scans.read(db, revision), vector, limit)
                    if refine is None and len(packed) > depth:
                        cutoff = (packed[depth - 1][1] + packed[depth][1]) / 2
                        revisit = [
                            cid for cid, score, step in packed if abs(score - cutoff) <= 2 * step
                        ]
                    elif refine == 0:
                        revisit = []
                    else:
                        revisit = [cid for cid, _, _ in packed]
                    rows = _rows(db, revisit)
                    full = dict(self._rerank(revision, vector, rows))
                    scores = [(cid, full.get(cid, score)) for cid, score, _ in packed]
                    scores.sort(key=lambda item: (-item[1], item[0]))
                    if mode == "hybrid":
                        words = _lexical(db, query, depth)
                        fused = defaultdict(float)
                        for ranking in (scores, words):
                            for rank, (cid, _) in enumerate(ranking[:depth], 1):
                                fused[cid] += 1.0 / (40 + rank)
                        rows.update(_rows(db, fused.keys() - rows.keys()))
                        for cid in fused:
                            fused[cid] += literal_boost(rows[cid][-2], query)
                        scores = sorted(fused.items(), key=lambda x: (-x[1], x[0]))
            rows.update(_rows(db, [cid for cid, _ in scores[:k] if cid not in rows]))
            if mode == "lexical":
                spans = {cid: _term_span(rows[cid][-2], query) for cid, _ in scores[:k]}
            hits = tuple(
                _hit(cid, rows[cid], score, query, spans.get(cid)) for cid, score in scores[:k]
            )
        return Results(revision, gaps, hits, (time.perf_counter() - begin) * 1000)
