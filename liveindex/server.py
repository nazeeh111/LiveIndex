"""Loopback-only HTTP API and workbench. No default file server or network clients."""

from __future__ import annotations

import json
import mimetypes
import secrets
import sqlite3
import threading
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from . import demo
from .ingest import sync, verified_bytes
from .media import render
from .models import Conflict, Source

STATIC = Path(__file__).with_name("static")
LIMIT = 1024 * 1024


def _integer(value, low=0, high=2**63 - 1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer in {low}..{high}")
    return value


def _param(params, key, default=0):
    return _integer(int(params.get(key, [default])[0]))


def sources(index, params):
    offset = _param(params, "offset")
    limit = min(200, max(1, _param(params, "limit", 50)))
    with index._snapshot() as (db, revision):
        if "revision" in params and revision != _param(params, "revision"):
            raise Conflict("Source list changed. Reload the first page")
        cursor = db.execute(
            """SELECT key,kind,size,at,digest,issue,
             (SELECT min(id) FROM chunks WHERE key=s.key),root
             FROM sources AS s ORDER BY key LIMIT ? OFFSET ?""",
            (limit + 1, offset),
        )
        records = [
            dict(
                zip(
                    ("key", "kind", "bytes", "source_revision", "digest", "issue", "chunk", "root"),
                    row,
                    strict=True,
                )
            )
            for row in cursor
        ]
        if hasattr(index, "first_region"):
            for item in records:
                if item["chunk"] is None:
                    item["chunk"] = index.first_region(db, item["key"])
        return {
            "revision": revision,
            "items": records[:limit],
            "next": offset + limit if len(records) > limit else None,
        }


def source(index, params, page_image=False, original=False):
    revision = _param(params, "revision")
    chunk = _integer(int(params.get("chunk", ["0"])[0]), low=-(2**63 - 1))
    with index._snapshot() as (db, current):
        if current != revision:
            raise Conflict("Search result is out of date. Refresh to see this revision")
        row = index._locate(db, chunk)
        if row is None:
            raise LookupError("Source no longer indexed")
        key, root, kind, digest, at, page, box, line, col, text = row
        info = {
            "key": key,
            "kind": kind,
            "revision": revision,
            "source_revision": at,
            "digest": digest,
            "line": line,
            "column": col,
            "page": page,
            "box": json.loads(box) if box else None,
            "chunk": chunk,
            "text": text,
            "file": bool(root),
        }
        if not root:
            if original or page_image:
                raise ValueError("This source has no backing file")
            context = "".join(
                r[0] for r in db.execute("SELECT body FROM chunks WHERE key=? ORDER BY id", (key,))
            )
            # A custom extractor can store only fragments. Older note imports
            # could also omit whitespace-only parts. Never edit a partial copy.
            info["context_complete"] = sha256(context.encode()).hexdigest() == digest
            if info["context_complete"]:
                info["context"] = context
            return info
    # File bytes must still match the evidence before we show surrounding context.
    _, _, raw = verified_bytes(index, chunk, revision)
    if original:
        return raw, Path(key).name
    if page_image:
        if page is None or kind not in {"pdf", "image"}:
            raise ValueError("No page image for this source")
        if (
            root == str(demo.ROOT)
            and kind == "pdf"
            and digest == json.loads((demo.DATA / "scan.json").read_text())["sha256"]
        ):
            return (demo.DATA / f"{page}.png").read_bytes()
        return render(raw, kind, page)
    if kind in {"text", "code", "notebook"}:
        context = raw.decode("utf-8-sig")
        if kind == "notebook":
            context = "".join(json.loads(context)["cells"][page - 1]["source"])
        info["context"] = context
    return info


def change(index, data):
    expected = _integer(data.get("expected_revision"))
    updates = data.get("upserts", [])
    deleted = data.get("delete", [])
    if not isinstance(updates, list) or not isinstance(deleted, list) or not (updates or deleted):
        raise ValueError("Supply a nonempty upserts or delete list")
    batch = []
    for item in updates:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("text"), str)
            or not item["text"].strip()
        ):
            raise ValueError("Each upsert needs a key and nonblank text")
        batch.append(Source.text(item.get("key"), item["text"]))
    keys = [s.key for s in batch] + deleted
    if any(not isinstance(k, str) or not k or len(k) > 1024 or k.startswith("/") for k in keys):
        raise ValueError("Use relative logical keys up to 1024 characters")
    if len(set(keys)) != len(keys):
        raise ValueError("Repeated key in one change")
    with index._snapshot() as (db, rev):
        if rev != expected:
            raise Conflict("Source list changed. Refresh before editing")
        for key in keys:
            if (
                data.get("create_only")
                and db.execute("SELECT 1 FROM sources WHERE key=?", (key,)).fetchone()
            ):
                raise Conflict("This name is in use. Choose another name")
            if db.execute(
                "SELECT 1 FROM sources WHERE key=? AND root IS NOT NULL", (key,)
            ).fetchone():
                raise ValueError("Use sync to update file-backed sources")
    return {"revision": index.apply(batch, delete=deleted, expected_revision=expected)}


class Handler(BaseHTTPRequestHandler):
    server_version = "LiveIndex"
    sys_version = ""

    def log_message(self, *args):
        # Queries, bearer tokens and local file names must stay out of logs.
        pass

    def respond(self, data, status=200, mime="application/json", name=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
        )
        if name:
            self.send_header(
                "Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe="")
            )
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected application/json")
        length = _integer(int(self.headers.get("Content-Length", "-1")), 1, LIMIT)
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise TypeError("Expected a JSON object")
        return data

    def route(self):
        server = self.server
        authority = f"127.0.0.1:{server.server_port}"
        if (
            self.headers.get("Host") != authority
            or self.headers.get("Origin", f"http://{authority}") != f"http://{authority}"
        ):
            return self.respond({"error": "Unexpected origin or host"}, 403)
        url = urlsplit(self.path)
        params = parse_qs(url.query, max_num_fields=10)
        path = url.path
        if self.command == "GET" and (path == "/" or path.startswith("/static/")):
            name = "index.html" if path == "/" else path.removeprefix("/static/")
            file = STATIC / name
            if (
                not name
                or "/" in name
                or "\\" in name
                or name.startswith(".")
                or not file.is_file()
            ):
                raise LookupError("Unknown asset")
            mime = mimetypes.guess_type(file)[0] or "application/octet-stream"
            return self.respond(file.read_bytes(), mime=mime)
        auth = self.headers.get("Authorization", "")
        if not secrets.compare_digest(auth.encode(), ("Bearer " + server.token).encode()):
            return self.respond({"error": "Open the URL printed by LiveIndex to reconnect"}, 401)
        index = server.index
        if self.command == "GET":
            if path == "/api/status":
                return self.respond(
                    index.status()
                    | {
                        "writable": server.writable,
                        "demo": server.demo,
                        "collection": str(server.collection) if server.collection else None,
                        "name": index.path.stem,
                    }
                )
            if path == "/api/sources":
                return self.respond(sources(index, params))
            if path == "/api/source":
                return self.respond(source(index, params))
            if path == "/api/page":
                return self.respond(source(index, params, page_image=True), mime="image/png")
            if path == "/api/original":
                raw, name = source(index, params, original=True)
                return self.respond(raw, mime="application/octet-stream", name=name)
        if self.command == "POST":
            data = self.body()
            if path == "/api/search":
                refine = data.get("refine")
                if refine is not None:
                    _integer(refine, 0, 10000)
                return self.respond(
                    index.search(
                        data.get("query"),
                        mode=data.get("mode", "hybrid"),
                        k=_integer(data.get("k", 10), 1, 100),
                        refine=refine,
                    ).as_dict()
                )
            if not server.writable:
                return self.respond({"error": "Server is read-only"}, 403)
            if path == "/api/changes":
                return self.respond(change(index, data))
            if path == "/api/sync" and server.collection:
                return self.respond(sync(index, server.collection))
            if path == "/api/maintenance":
                action = data.get("action")
                if not server.maintenance.acquire(blocking=False):
                    raise Conflict("Maintenance already running")
                try:
                    if action == "rebuild":
                        return self.respond({"revision": index.rebuild()})
                    if action == "compact":
                        return self.respond(index.compact())
                    raise ValueError("Expected rebuild or compact")
                finally:
                    server.maintenance.release()
        raise LookupError("Unknown endpoint")

    def dispatch(self):
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError):
            return
        except Conflict as exc:
            self.respond({"error": str(exc)}, 409)
        except (LookupError, FileNotFoundError) as exc:
            self.respond({"error": str(exc)}, 404)
        except (ValueError, TypeError, OverflowError) as exc:
            self.respond({"error": str(exc)}, 400)
        except (RuntimeError, sqlite3.Error, OSError) as exc:
            self.respond({"error": str(exc)}, 503)

    do_GET = dispatch
    do_POST = dispatch


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, index, *, port=0, writable=False, collection=None, sample=False):
        self.index = index
        self.token = secrets.token_urlsafe(32)
        self.writable = writable
        self.demo = sample
        self.collection = Path(collection).resolve() if collection else None
        self.maintenance = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(120)
        return connection, address

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/#{self.token}"
