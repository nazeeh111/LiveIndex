"""A literal belongs to the passage containing its first character."""

import random
from dataclasses import replace

import pytest

from liveindex import Conflict, Index, Part, Source, split
from liveindex.server import source


def reopen(index, revision, hit):
    return source(index, {"chunk": [str(hit.chunk)], "revision": [str(revision)]})


def test_long_repeated_quote_reopens_the_starting_chunk_and_rejects_stale_editions(tmp_path):
    db = Index(tmp_path / "index")
    quote = "α" + "b" * 1100 + "ω"
    body = "x" * 1500 + ("-" + quote) * 4
    revision = db.put("log", body)
    result = db.search(quote, mode="literal")

    assert [hit.column for hit in result.hits] == [1502, 2605, 3708, 4811]
    assert len({hit.chunk for hit in result.hits}) == 4
    for hit in result.hits:
        opened = reopen(db, revision, hit)
        assert opened["line"] == hit.line == 1
        assert opened["column"] + hit.start == hit.column
        assert opened["text"][hit.start] == "α"
        assert opened["context"] == body
        assert opened["source_revision"] == hit.source_revision == revision
        assert hit.text[hit.start : hit.end] == quote

    db.put("log", "revision two", expected_revision=revision)
    with pytest.raises(Conflict):
        reopen(db, revision, result.hits[0])
    assert not db.search(quote, mode="literal").hits
    assert db.check(deep=True) == revision + 1


def test_overlapping_hits_start_in_different_passages_and_k_preserves_order(tmp_path):
    db = Index(tmp_path / "index")
    parts = tuple(Part("a", column=col) for col in range(1, 11))
    db.apply([replace(Source.text("short", "a" * 10), parts=parts)])
    for k in (1, 3, 8, 10):
        hits = db.search("aaa", mode="literal", k=k).hits
        assert [h.column for h in hits] == list(range(1, min(k, 8) + 1))
        assert all(h.text[h.start : h.end] == "aaa" for h in hits)


def test_never_bridge_sources_pages_coordinate_gaps_or_ocr_regions(tmp_path):
    db = Index(tmp_path / "index")
    box = (0.1, 0.1, 0.2, 0.2)

    def fragments(key, *parts):
        return replace(Source.text(key, "abc"), parts=parts)

    db.apply(
        [
            fragments("a", Part("a"), Part("b", column=2)),
            fragments("b", Part("c", column=3)),
            fragments("gap", Part("a"), Part("bc", column=3)),
            fragments("page", Part("a", page=1), Part("bc", page=2, column=2)),
            fragments("box", Part("a"), Part("b", column=2, box=box), Part("c", column=3)),
            fragments("boxed", Part("abc", box=box)),
        ]
    )
    (hit,) = db.search("abc", mode="literal").hits
    assert hit.key == "boxed" and hit.box == box


def test_passage_positions_match_a_whole_source_oracle_across_small_splits(tmp_path):
    rng = random.Random(725)
    db = Index(tmp_path / "index")
    cases = {}
    queries = {"a", "aa", "a\na", "a😊", "unmatched"}
    for i in range(12):
        key = f"doc-{i:02}"
        text = "".join(rng.choices("aa_b.é😊\n ", k=190))
        parts = split(text, limit=rng.randint(16, 33))
        cases[key] = text, parts
        for size in (3, 26, 83, 145):
            start = rng.randrange(len(text) - size)
            queries.add(text[start : start + size])

    db.apply([replace(Source.text(key, text), parts=parts) for key, (text, parts) in cases.items()])
    for query in sorted(queries):
        if not query.strip():
            continue
        expected = []
        for key, (text, parts) in cases.items():
            offset = 0
            for part in parts:
                pos = text.find(query, offset)
                offset += len(part.text)
                if 0 <= pos < offset:
                    expected.append(
                        (key, text.count("\n", 0, pos) + 1, pos - text.rfind("\n", 0, pos))
                    )
        actual = db.search(query, mode="literal", k=1000)
        assert [(h.key, h.line, h.column) for h in actual.hits] == expected
        assert all(h.text[h.start : h.end] == query for h in actual.hits)
