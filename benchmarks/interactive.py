"""Second, independent experiment for the scan cache and reader scheduling."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .engines import Live
from .replay import Session, dump, load, oracle, score
from .streams import CPYTHON, Size, cpython, encoded, manifest, schedule, sha

MIB = 1024**2
# Tuple entries are full-vector MiB, packed MiB and maximum grace in milliseconds.
OPTIONS = {
    "stream": (32, 0, 0),
    "grace": (32, 0, 40),
    "prefix": (8, 24, 0),
    "combined": (8, 24, 40),
    "small": (4, 4, 40),
    "low": (8, 0, 0),
}
SEEDS = (811, 1543, 3907)
# Synthetic development stream and a held-out CPython C source/documentation stream.
DEV = Size(4096, 4, 32, 8, 2, 2)
EVAL = Size(40960, 16, 256, 16, 2, 4)


def records():
    """Only the C implementation and documentation. No Lib/*.py inputs from replay 1."""
    roots = ["Include", "Modules", "Parser", "Python", "Objects", "Programs", "Doc"]
    ignore = re.compile(
        r"generated|clinic|unicodedata|htmlentity|frozen_modules|unicodeobject|"
        r"unicodetype|unicodename|cases\.c|test/data/"
    )
    archive = ["git", "-C", str(cpython()), "archive", CPYTHON, "--", *roots]
    seen = set()
    with subprocess.Popen(archive, stdout=subprocess.PIPE) as source:
        with tarfile.open(fileobj=source.stdout, mode="r|") as files:
            for member in files:
                path = member.name
                if (
                    not member.isfile()
                    or ignore.search(path)
                    or not path.endswith((".c", ".h", ".rst"))
                ):
                    continue
                text = files.extractfile(member).read().decode("utf8", errors="replace")
                line = 1
                for i in range(0, len(text), 256):
                    body = text[i : i + 256]
                    terms = list(dict.fromkeys(re.findall(r"[A-Za-z_][a-zA-Z0-9_]{4,}", body)))
                    prompt = " ".join(terms[:3])
                    if (
                        len(terms) >= 3
                        and prompt not in seen
                        and "\0" not in body
                        and len(body) >= 128
                    ):
                        seen.add(prompt)
                        yield {
                            "kind": "excerpt",
                            "text": body,
                            "query": prompt,
                            "source": path,
                            "line": line,
                            "digest": sha(body),
                        }
                    line += body.count("\n")
        if source.wait():
            raise RuntimeError("Cannot read the pinned CPython archive")


def stream(seed, dev=False):
    size = DEV if dev else EVAL
    count = size.initial + 2 * size.churn * size.rounds
    if dev:
        docs = []
        for i in range(count):
            body = f"def update_field_{i}(): return sensor_{i} * scale_{i % 19}"
            docs.append(
                {
                    "kind": "excerpt",
                    "text": body,
                    "query": f"update_field_{i}",
                    "source": f"test/{i}",
                    "line": 1,
                    "digest": sha(body),
                }
            )
    else:
        docs = list(records())
        if len(docs) < count:
            raise ValueError(f"Found only {len(docs)} distinct C and documentation prompts")
        random.Random(seed).shuffle(docs)
        docs = docs[:count]
    return schedule("development" if dev else "interactive", seed, size, docs)


class Interactive(Session):
    def open_engine(self, model):
        full, packed, grace = OPTIONS[self.name]
        return Live(
            self.root,
            "live8",
            model,
            self.docs,
            self.n,
            cache_bytes=full * MIB,
            scan_cache_bytes=packed * MIB,
            read_grace_ms=grace,
        )


def launch(seed, output, dev):
    trace = stream(seed, dev)
    folder = Path(".work/replays")
    folder.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(dir=folder))
    output.mkdir(exist_ok=True, parents=True)
    prefix = f"{trace['suite']}-portable-{seed}"
    path = base / "stream.json"
    path.write_text(encoded(trace))
    first = output / f"{prefix}-manifest.jsonl.gz"
    if first.exists():
        raise FileExistsError(first)
    dump(first, [manifest(trace)])
    order = list(OPTIONS)
    random.Random(seed).shuffle(order)
    for engine in ["oracle", *order]:
        root = base / engine
        root.mkdir()
        out = output / f"{prefix}-{engine}.jsonl.gz"
        print(seed, engine, flush=True)
        if out.exists():
            raise FileExistsError(out)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "benchmarks.interactive",
                "--child",
                engine,
                "--source",
                str(path),
                "--root",
                str(root),
                "--output",
                str(out),
            ],
            check=True,
            env={**os.environ, "TMPDIR": str(root.resolve())},
        )
        if engine == "oracle":
            truth = load(out)
        else:
            rows = score(trace, truth, load(out))
            dump(out, rows)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, choices=SEEDS, default=SEEDS[0])
    ap.add_argument("--output", type=Path, default=Path("evidence"))
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--child", choices=(*OPTIONS, "oracle"))
    ap.add_argument("--source", type=Path)
    ap.add_argument("--root", type=Path)
    args = ap.parse_args()
    if args.count:
        print(sum(1 for _ in records()))
    elif args.child:
        trace = json.loads(args.source.read_text())
        assert sha(encoded({k: v for k, v in trace.items() if k != "sha256"})) == trace["sha256"]
        if args.child == "oracle":
            oracle(trace, "portable", args.output)
        else:
            Interactive(trace, args.root, args.child, "portable").run(args.output)
    else:
        launch(args.seed, args.output, args.dev)
