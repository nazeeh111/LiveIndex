"""Explicit root reconciliation. File bytes are read once for both digest and extraction."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from .models import Conflict, Part, Source, split

TEXT = frozenset(
    [
        "txt",
        "md",
        "mdx",
        "rst",
        "org",
        "adoc",
        "csv",
        "tsv",
        "json",
        "jsonl",
        "yaml",
        "yml",
        "toml",
        "ini",
        "html",
        "htm",
        "xml",
        "css",
        "scss",
        "py",
        "pyi",
        "ipynb",
        "js",
        "jsx",
        "mjs",
        "cjs",
        "ts",
        "tsx",
        "go",
        "rs",
        "c",
        "h",
        "cc",
        "cxx",
        "cpp",
        "hpp",
        "m",
        "mm",
        "swift",
        "rb",
        "java",
        "kt",
        "scala",
        "lua",
        "sql",
        "sh",
        "zsh",
        "bash",
        "fish",
        "pl",
        "r",
        "dart",
        "cs",
        "fs",
        "ex",
        "exs",
        "php",
        "hs",
        "tex",
        "log",
        "zig",
        "vue",
        "svelte",
        "conf",
    ]
)
IMAGES = frozenset(["png", "jpg", "jpeg", "tif", "tiff", "webp", "heic", "bmp"])
SKIP = {"node_modules", "__pycache__", "venv", "target", "dist", "build", "vendor"}
BASENAMES = {"makefile", "license", "dockerfile", "readme", "changelog"}
PRIVATE = {"id_rsa", "id_ed25519", "credentials", "credentials.json", "secrets.json"}
MAX_FILE = 32 * 1024**2


def _safe_read(path, root, limit):
    # Reject path traversal and links, including symlinks in intermediate components.
    relative = path.relative_to(root)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in relative.parts[:-1]:
            if component == "..":
                raise ValueError("Path escapes collection")
            sub = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = sub
        if not relative.parts or ".." in relative.parts:
            raise ValueError("Invalid source path")
        handle = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)
    with os.fdopen(handle, "rb") as src:
        before = os.fstat(handle)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Not a regular file")
        if before.st_size > limit:
            raise ValueError(f"Over {limit} byte file limit")
        data = src.read(limit + 1)
        after = os.fstat(handle)
        if len(data) != before.st_size or (before.st_mtime_ns, before.st_size) != (
            after.st_mtime_ns,
            after.st_size,
        ):
            raise ValueError("Changed during read")
    return data


def verified_bytes(index, chunk: int, revision: int, *, limit=MAX_FILE):
    """Read only the registered file and verify the exact indexed content before navigating."""
    with index._snapshot() as (db, current):
        if current != revision:
            raise Conflict("Results are from a different revision. Search again")
        row = db.execute(
            "SELECT key,root,digest,kind FROM chunks JOIN sources USING(key) WHERE id=?", (chunk,)
        ).fetchone()
        if not row or not row[1]:
            raise ValueError("No file for this result")
        key, root, digest, kind = row
        raw = _safe_read(Path(key), Path(root), limit)
        if sha256(raw).hexdigest() != digest:
            raise Conflict("Source changed on disk. Sync and search again")
        return key, kind, raw


def _run(command, raw):
    result = subprocess.run(command, input=raw, capture_output=True, check=True, timeout=90)
    return result.stdout.decode("utf-8")


def _extract(raw, suffix):
    pdf = suffix == "pdf"
    if sys.platform == "darwin":
        from .apple import recognize

        result = recognize(raw, pdf)
        parts = []
        for fragment in result["fragments"]:
            text, page = fragment["text"], fragment["page"]
            if box := fragment.get("box"):
                parts.append(Part(text, page=page, box=tuple(box)))
            else:
                parts.extend(split(text, page=page))
        return parts, result["issues"]
    if pdf:
        text = _run(["pdftotext", "-layout", "-", "-"], raw)
        pages = text.removesuffix("\f").split("\f")
        parts = [part for i, page in enumerate(pages, 1) for part in split(page, page=i)]
        return parts, ["PDF text layer only. Image content was not read"]
    text = _run(["tesseract", "stdin", "stdout"], raw)
    return list(split(text, page=1)), []


def extract(path: Path, raw: bytes, root: str):
    suffix = path.suffix.lower().lstrip(".")
    digest = sha256(raw).hexdigest()
    kind = "pdf" if suffix == "pdf" else "image" if suffix in IMAGES else "text"
    issues = []
    try:
        if kind in {"pdf", "image"}:
            parts, issues = _extract(raw, suffix)
        else:
            text = raw.decode("utf-8-sig")
            if "\x00" in text:
                raise ValueError("Binary content")
            if suffix == "ipynb":
                cells = json.loads(text)["cells"]
                if not isinstance(cells, list):
                    raise TypeError("Expected a notebook cell list")
                parts = []
                for n, cell in enumerate(cells, 1):
                    if not isinstance(cell, dict) or not isinstance(
                        cell.get("source"), (list, str)
                    ):
                        raise TypeError(f"Invalid source in notebook cell {n}")
                    parts.extend(split("".join(cell["source"]), page=n))
                kind = "notebook"
            else:
                parts = list(split(text))
                if suffix not in {"txt", "md", "rst", "org", "adoc", "csv", "tsv", "log", ""}:
                    kind = "code"
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        issues = [f"{type(exc).__name__}: {str(exc)[:200]}"]
        parts = []
    if not parts and not issues:
        issues.append("No indexable text")
    return Source(str(path), tuple(parts), digest, len(raw), kind, "; ".join(issues) or None, root)


def sync(index, directory, *, batch_size=64, limit=MAX_FILE):
    """Reconcile one directory in bounded commits. An incomplete walk never implies deletion."""
    root = Path(directory).resolve()
    if batch_size < 1 or limit < 1:
        raise ValueError("Expected positive limits")
    if any(part in {".aws", ".ssh", ".git", ".kube", ".gnupg"} for part in root.parts):
        raise ValueError("Private configuration directories cannot be collection roots")
    with index._snapshot() as (db, rev):
        owners = db.execute(
            "SELECT DISTINCT root FROM sources WHERE root IS NOT NULL UNION SELECT root FROM incomplete"
        )
        for (owner,) in owners:
            other = Path(owner)
            if other != root and (root.is_relative_to(other) or other.is_relative_to(root)):
                raise ValueError(f"Overlapping collection root already registered: {owner}")
        old = {
            key: (digest, issue)
            for key, digest, issue in db.execute(
                "SELECT key,digest,issue FROM sources WHERE root=?", (str(root),)
            )
        }
    if not root.is_dir():
        if old:
            index.apply(
                expected_revision=rev,
                _scan=(str(root), "Root unavailable. Existing files retained"),
            )
        raise FileNotFoundError(f"Collection directory unavailable: {root}")
    pending, errors = [], []
    changed = skipped = 0
    db_name = str(index.path.resolve())

    def flush():
        nonlocal rev
        if pending:
            rev = index.apply(
                pending,
                expected_revision=rev,
                _scan=(str(root), "Scan incomplete. Sync this root again"),
            )
            pending.clear()

    for parent, dirs, files in os.walk(root, onerror=errors.append):
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".") and d not in SKIP and not (Path(parent) / d).is_symlink()
        )
        for name in sorted(files):
            path = Path(parent) / name
            key = str(path)
            lower = name.casefold()
            if (
                name.startswith(".")
                or lower in PRIVATE
                or ".env." in lower
                or lower.endswith(".env")
                or path.is_symlink()
                or key in {db_name, db_name + "-wal", db_name + "-shm"}
            ):
                skipped += 1
                continue
            suffix = path.suffix.lower().lstrip(".")
            if suffix not in TEXT | IMAGES | {"pdf"} and lower not in BASENAMES:
                skipped += 1
                continue
            previous = old.pop(key, None)
            try:
                raw = _safe_read(path, root, limit)
                if previous == (sha256(raw).hexdigest(), None):
                    continue
                source = extract(path, raw, str(root))
            except (OSError, ValueError) as exc:
                source = Source(key, (), "", 0, "unreadable", str(exc), str(root))
            pending.append(source)
            changed += 1
            if len(pending) > batch_size:
                last = pending.pop()
                flush()
                pending.append(last)
    issue = f"Incomplete walk. Missing paths retained. First error: {errors[0]}" if errors else None
    rev = index.apply(
        pending,
        delete=[] if errors else sorted(old),
        expected_revision=rev,
        _scan=(str(root), issue),
    )
    with index._snapshot() as (db, current):
        if rev != current:
            raise Conflict("Index changed before the sync report. Read status again")
        gaps = index._gaps(db)
    return {
        "revision": rev,
        "processed": changed,
        "deleted": 0 if errors else len(old),
        "skipped": skipped,
        "gaps": gaps,
    }


def detach(index, directory):
    """Forget a complete collection including a missing root. Never remove files."""
    root = str(Path(directory).resolve())
    with index._snapshot() as (db, rev):
        keys = [k for (k,) in db.execute("SELECT key FROM sources WHERE root=?", (root,))]
    return index.apply(delete=keys, expected_revision=rev, _scan=(root, None))
