from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
import tempfile
from pathlib import Path
from time import sleep

from . import __version__
from .ingest import detach, sync
from .models import Conflict
from .search import MODES, Index
from .vectors import VectorCache


def mib(value):
    amount = float(value)
    if not math.isfinite(amount) or not 0 <= amount <= 2**43:
        raise argparse.ArgumentTypeError("Expected a nonnegative finite MiB budget")
    return int(amount * 1024**2)


def command():
    parser = argparse.ArgumentParser(
        prog="liveindex", description="Search a local file collection at one revision."
    )
    parser.add_argument("--version", action="version", version=f"LiveIndex {__version__}")
    parser.add_argument("--db", help="Database file (default .liveindex/index.db)")
    parser.add_argument("--vision", type=Path, help="Opt-in local CLIP model directory")
    parser.add_argument("--encoder", choices=["portable", "apple", "minilm"])
    parser.add_argument("--model", type=Path, help="Offline MiniLM assets directory")
    parser.add_argument("--bits", type=int, choices=[4, 8])
    parser.add_argument("--policy", choices=VectorCache.POLICIES, default="adaptive")
    parser.add_argument(
        "--cache-mib", type=mib, default=None, help="Full vector cache in MiB (default 4)"
    )
    parser.add_argument(
        "--scan-cache-mib",
        type=mib,
        default=None,
        help="Packed scan MiB (default 4, or 0 with explicit --cache-mib)",
    )
    parser.add_argument(
        "--read-grace-ms",
        type=float,
        default=40,
        help="Maximum head start for active searches before background encoding (0..1000 ms, default 40)",
    )
    parser.add_argument(
        "--encoder-batch", type=int, help="Maximum rows per uninterrupted encoder call (1..32)"
    )
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("serve", "demo"):
        sub = commands.add_parser(
            name,
            help="Start the local workbench"
            if name == "serve"
            else "Try the offline fieldbook sample",
        )
        sub.add_argument("--port", type=int, default=0)
        if name == "serve":
            sub.add_argument(
                "--write", action="store_true", help="Enable local note changes and maintenance"
            )
            sub.add_argument(
                "--collection",
                type=Path,
                help="Allow rescanning this directory when --write is set",
            )
    for name in ("sync", "watch"):
        sub = commands.add_parser(
            name, help="Reconcile a directory" + (" repeatedly" if name == "watch" else "")
        )
        sub.add_argument("directory", type=Path)
        sub.add_argument("--batch", type=int, default=64)
        sub.add_argument(
            "--force", action="store_true", help="Repeat extraction on unchanged files"
        )
        if name == "watch":
            sub.add_argument("--interval", type=float, default=5.0)
    sub = commands.add_parser(
        "detach", help="Forget an indexed directory without deleting its files"
    )
    sub.add_argument("directory")
    sub = commands.add_parser("put", help="Insert or replace an in-memory text source")
    sub.add_argument("key")
    sub.add_argument("text")
    sub = commands.add_parser("delete", help="Forget keys without changing the original files")
    sub.add_argument("keys", nargs="+")
    sub = commands.add_parser("search", help="Search the current revision")
    sub.add_argument("query")
    sub.add_argument("-k", type=int, default=10)
    sub.add_argument("--mode", choices=(*MODES, "visual"), default="hybrid")
    sub.add_argument("--refine", type=int)
    sub.add_argument("--json", action="store_true")
    for name in ("status", "check", "rebuild", "compact"):
        sub = commands.add_parser(name)
        if name == "check":
            sub.add_argument("--deep", action="store_true")
    return parser


def open_index(args):
    db = Path(args.db or ".liveindex/index.db").absolute()
    encoder = args.encoder
    if encoder is None and db.is_file() and db.stat().st_size:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA application_id").fetchone()[0] == 0x4C495658:
                name = con.execute("SELECT fingerprint FROM state").fetchone()[0]
                if name.startswith("apple-sentence-en/"):
                    encoder = "apple"
                if name.startswith("minilm/"):
                    encoder = "minilm"
        finally:
            con.close()
    instance = None
    if encoder == "apple":
        from .apple import Apple

        instance = Apple()
    if encoder == "minilm" or (encoder is None and args.model):
        from .minilm import MiniLM

        if not args.model:
            raise ValueError("Specify --model PATH for the local MiniLM encoder")
        instance = MiniLM(args.model)
    options = {}
    cls = Index
    if args.vision:
        from .clip import Clip
        from .visual import VisualIndex

        cls = VisualIndex
        options["vision"] = Clip(args.vision)
    return cls(
        db,
        **options,
        encoder=instance,
        bits=args.bits,
        policy=args.policy,
        cache_bytes=args.cache_mib,
        scan_cache_bytes=args.scan_cache_mib,
        read_grace_ms=args.read_grace_ms,
        encoder_batch_size=args.encoder_batch,
    )


def output(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def _serve(index, args):
    from .demo import scan
    from .server import Server

    sample = args.action == "demo"
    if sample:
        scan(index)
    if not 0 <= args.port <= 65535:
        raise ValueError("Invalid port")
    with Server(
        index,
        port=args.port,
        writable=sample or args.write,
        collection=getattr(args, "collection", None),
        sample=sample,
    ) as server:
        print(server.url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0


def run(args):
    action = args.action
    if action == "demo":
        if args.db or args.vision:
            raise ValueError(
                "The demo uses an isolated text and OCR database. Omit --db and --vision"
            )
        with tempfile.NamedTemporaryFile(suffix=".db") as file:
            args.db = file.name
            try:
                return _serve(open_index(args), args)
            finally:
                Path(file.name + "-writer").unlink(missing_ok=True)
    index = open_index(args)
    if action == "serve":
        return _serve(index, args)
    if action in {"sync", "watch"}:
        while True:
            try:
                result = sync(index, args.directory, batch_size=args.batch, force=args.force)
            except (Conflict, OSError, sqlite3.OperationalError) as exc:
                if action != "watch":
                    raise
                output({"retry": str(exc)})
                sleep(max(0.25, args.interval))
                continue
            output(result)
            if action != "watch":
                return 2 if result["gaps"] else 0
            sleep(max(0.25, args.interval))
    if action == "search":
        res = index.search(args.query, mode=args.mode, k=args.k, refine=args.refine)
        if args.json:
            output(res.as_dict())
        else:
            print(
                f"Revision {res.revision} · {len(res.hits)} hits · {res.gaps} gaps · {res.elapsed_ms:.2f} ms"
            )
            for hit in res.hits:
                page = f" page {hit.page}" if hit.page else ""
                preview = (
                    hit.text[max(0, hit.start - 42) : hit.start + 120].strip().replace("\n", " ")
                )
                print(f"{hit.key}{page}:{hit.line}:{hit.column}  {preview}")
    elif action == "put":
        output({"revision": index.put(args.key, args.text)})
    elif action == "detach":
        output({"revision": detach(index, args.directory)})
    elif action == "delete":
        output({"revision": index.delete(*args.keys)})
    elif action == "check":
        output({"verified_revision": index.check(deep=args.deep)})
    elif action == "rebuild":
        output({"rebuilt_revision": index.rebuild()})
    else:
        output(getattr(index, action)())
    return 0


def main():
    try:
        return run(command().parse_args())
    except (ValueError, RuntimeError, OSError, sqlite3.Error, Conflict) as exc:
        print(f"liveindex: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
