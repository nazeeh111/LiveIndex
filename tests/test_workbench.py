import io
import json
from types import SimpleNamespace

import pytest

from liveindex import Index
from liveindex.demo import scan
from liveindex.ingest import sync
from liveindex.media import parse_tsv
from liveindex.server import Handler


@pytest.fixture()
def api(tmp_path):
    index = Index(tmp_path / "index")
    scan(index)
    server = SimpleNamespace(
        index=index, server_port=8008, token="test", demo=True, collection=None, writable=True
    )

    def request(
        path, body=None, *, authorized=True, host="127.0.0.1:8008", origin="http://127.0.0.1:8008"
    ):
        payload = json.dumps(body).encode() if body is not None else b""
        stream = io.BytesIO()
        envelope = [
            f"{'POST' if body is not None else 'GET'} {path} HTTP/1.1",
            f"Host: {host}",
            f"Origin: {origin}",
            "Content-Type: application/json",
            f"Content-Length: {len(payload)}",
        ]
        if authorized:
            envelope.append("Authorization: Bearer test")
        raw = ("\r\n".join(envelope) + "\r\n\r\n").encode() + payload

        class Fixture(Handler):
            def setup(self):
                self.rfile = io.BytesIO(raw)
                self.wfile = stream

            def finish(self):
                pass

        Fixture(None, ("127.0.0.1", 10007), server)
        head, reply = stream.getvalue().split(b"\r\n\r\n", 1)
        assert b"Cache-Control: no-store" in head
        return int(head.split()[1]), json.loads(reply) if b"application/json" in head else reply

    return request, index


def test_status_and_access(api):
    request, index = api
    assert request("/", authorized=False)[0] == 200
    assert request("/api/status", authorized=False)[0] == 401
    assert request("/api/status", host="other:8008")[0] == 403
    assert request("/api/status", origin="https://unrelated.example")[0] == 403
    assert request("/static/../README.md")[0] == 404
    assert request("/api/search", {"query": "test", "k": "cast me"})[0] == 400
    status = request("/api/status")[1]
    assert status["chunks"] > 20 and not status["gaps"] and status["demo"]
    assert request("/api/sources?limit=2")[1]["next"] == 2
    assert request("/api/changes", {"expected_revision": 1, "delete": ["/unregistered"]})[0] == 400
    assert index.revision == 1


def test_scan_and_source_revision(api):
    request, index = api
    answer = request("/api/search", {"query": "Clock drift"})[1]
    hit = answer["hits"][0]
    assert hit["page"] == 2 and hit["box"] and hit["text"] == "Clock drift"
    params = f"?revision=1&chunk={hit['chunk']}"
    assert request("/api/page" + params)[1][:4] == b"\x89PNG"
    assert request("/api/original" + params)[1].startswith(b"%PDF-")
    assert request("/api/source" + params)[1]["box"] == hit["box"]
    index.put("new", "another")
    assert request("/api/source" + params)[0] == 409
    assert request("/api/page" + params)[0] == 409


def test_local_writes(api):
    request, index = api
    new = {"expected_revision": 1, "upserts": [{"key": "tidal", "text": "<html>quayside</html>"}]}
    assert request("/api/changes", new) == (200, {"revision": 2})
    assert request("/api/changes", new)[0] == 409
    assert request("/api/changes", new | {"expected_revision": 2, "create_only": True})[0] == 409
    assert (
        request("/api/search", {"query": "quayside", "mode": "literal"})[1]["hits"][0]["key"]
        == "tidal"
    )
    assert request("/api/changes", {"expected_revision": 2, "delete": ["tidal"]})[0] == 200
    assert not request("/api/search", {"query": "quayside", "mode": "literal"})[1]["hits"]
    assert index.check(deep=True) == 3


def test_bad_files_and_ocr_boxes(tmp_path):
    pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / "bad.png").write_bytes(b"not an image")
    index = Index(tmp_path / "i")
    assert len(sync(index, tmp_path)["gaps"]) == 2
    tsv = "1 1 0 0 0 0 0 0 100 50 -1\n5 1 1 1 1 1 10 5 20 10 94 tide\n5 1 1 1 1 2 40 5 20 10 91 level".replace(
        " ", "\t"
    )
    line = parse_tsv(tsv, 3)[0]
    assert line.text == "tide level"
    assert line.box == (0.1, 0.1, 0.5, 0.2)
    assert line.page == 3


def test_whitespace_roundtrip_and_legacy_incomplete_note(api):
    request, index = api
    body = " \n" * 620 + "entry\n" + "\t " * 1100 + "\nexact_place\n" + " " * 1200
    index.put("note", body)
    answer = index.search("exact_place", mode="identifier")
    (hit,) = answer.hits
    assert hit.line == body[: body.index("exact_place")].count("\n") + 1
    status, data = request(f"/api/source?chunk={hit.chunk}&revision={answer.revision}")
    assert status == 200 and data["context"] == body
    assert data["context_complete"]
    from dataclasses import replace

    from liveindex import Part, Source

    # Simulate missing blank parts in a note written by an earlier development build.
    index.apply([replace(Source.text("earlier", body), parts=(Part("exact_place"),))])
    current = index.search("exact_place", mode="literal")
    old = next(h for h in current.hits if h.key == "earlier")
    status, data = request(f"/api/source?chunk={old.chunk}&revision={current.revision}")
    assert status == 200 and data["context_complete"] is False
    assert not data.get("context")
