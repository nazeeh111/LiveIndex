"""Build the release in a clean checkout, using only recorded public inputs."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
RECORDS = ROOT / "benchmarks" / "publication.json"
RAW = f"liveindex-measurements-{VERSION}"
VIDEO = "liveindex.webm"
REPORT = "liveindex-results.html"
PLUGIN = f"liveindex-vim-{VERSION}.zip"
SRC = f"liveindex-{VERSION}.tar.gz"
WHEEL = f"liveindex-{VERSION}-py3-none-any.whl"
ASSETS = (WHEEL, SRC, f"{RAW}.tar.gz", PLUGIN, VIDEO, REPORT)


def git(folder, *args):
    return subprocess.check_output(["git", "-C", str(folder), *args], text=True).strip()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checksums(files):
    return "".join(f"{sha(data)}  {name}\n" for name, data in sorted(files.items())).encode()


def check_public(name, data):
    """Screen only named, generated benchmark outputs. This is not a universal PII detector."""
    if name == VIDEO:
        if not data.startswith(b"\x1a\x45\xdf\xa3"):
            raise ValueError("Not a WebM recording")
        return
    if re.fullmatch(r"workbench-(1440|768|390|code|scan)\.png", name):
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Not a PNG capture")
        return
    if name.endswith(".jsonl.gz"):
        if not re.fullmatch(
            r"(mixed|neural|scale|smoke|development|interactive|questions|pacing)-"
            r"(portable|minilm|apple)-[0-9]+-[a-z0-9-]+\.jsonl\.gz",
            name,
        ):
            raise ValueError("Unexpected trace name")
        payload = gzip.decompress(data)
        if name.endswith("-manifest.jsonl.gz"):
            trace = json.loads(payload)
            for doc in trace["documents"]:
                if set(doc) != {"kind", "source", "line", "digest", "query_sha256"}:
                    raise ValueError("Only reconstruction metadata may be published")
        else:
            for record in payload.splitlines():
                row = json.loads(record)
                if not isinstance(row, dict) or {"text", "query", "documents"} & row.keys():
                    raise ValueError("Unexpected benchmark record")
    else:
        if not re.fullmatch(
            r"(apple|batches|calibration|clip|concurrency|contract|exact-(cpu|model)|"
            r"models(-[0-9]+)?|ocr|profile|scan|workbench)\.json",
            name,
        ):
            raise ValueError("Unexpected evidence file")
        payload = data
        json.loads(payload)
    # Check string escapes as well as the normal serialized paths.
    normalized = payload.replace(b"\\/", b"/")
    for phrase in (
        b"/Users/",
        b"/private/",
        b"/home/",
        b"Bearer ",
        b"github_pat_",
        b"ghp_",
        b"@users.",
        b"127.0.0.1:",
        b'"access_token"',
        b'"password"',
        b'"authorization"',
    ):
        if phrase in normalized:
            raise ValueError("Review potential private data before publishing")


def stage(directory, destination):
    """Validate the entire run before making any files available to the uploader."""
    approved = {}
    for item in sorted(directory.iterdir()):
        if item.is_symlink() or not item.is_file():
            raise ValueError("Expected only ordinary evidence files")
        raw = item.read_bytes()
        check_public(item.name, raw)
        approved[item.name] = raw
    if not approved:
        raise ValueError("No evidence to publish")
    destination.mkdir(exist_ok=False)
    for name, raw in approved.items():
        (destination / name).write_bytes(raw)
    print("Screened", len(approved), "generated files")


def record(checkout, selection, output):
    """Pin all selected bytes once. Build and verification do not rediscover files."""
    if git(checkout, "status", "--porcelain"):
        raise RuntimeError("Evidence checkout must be clean")
    files = {}
    for destination, group in sorted(selection.items()):
        run = group["run"]
        directory = checkout / "runs" / run
        chosen = [*directory.glob("*.jsonl.gz"), *(directory / name for name in group["extra"])]
        if len(chosen) != group["traces"] + len(group["extra"]):
            raise ValueError(f"Incomplete group {run}")
        for path in chosen:
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected a regular file")
            name = f"{destination}/{path.name}" if path.name != VIDEO else VIDEO
            if name in files:
                raise ValueError(f"Duplicate {name}")
            data = path.read_bytes()
            check_public(path.name, data)
            files[name] = {"source": path.relative_to(checkout).as_posix(), "sha256": sha(data)}
    result = {
        "repository": "https://github.com/nazeeh111/LiveIndex",
        "measurements": git(checkout, "rev-parse", "HEAD"),
        "files": files,
    }
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("Pinned", len(files), "public inputs at", result["measurements"])


def public_inputs(checkout, records=RECORDS):
    spec = json.loads(records.read_text())
    if git(checkout, "rev-parse", "HEAD") != spec["measurements"]:
        raise ValueError("Check out the measurements commit pinned in publication.json")
    for name, entry in spec["files"].items():
        relative = entry["source"]
        if not re.fullmatch(r"runs/[a-z0-9-]+/[a-z0-9_.-]+", relative):
            raise ValueError("Invalid source path")
        if not re.fullmatch(r"(?:[a-z0-9-]+/)*[a-z0-9_.-]+", name):
            raise ValueError("Invalid destination path")
        path = checkout / relative
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(checkout.resolve())
        ):
            raise ValueError(f"Missing or invalid evidence {relative}")
        data = path.read_bytes()
        if sha(data) != entry["sha256"]:
            raise ValueError(f"Evidence checksum mismatch for {relative}")
        check_public(path.name, data)
        yield name, data


def archive(path, files):
    # The outer tar and zip do not preserve local paths, clocks, owners or permissions.
    with (
        path.open("xb") as target,
        gzip.GzipFile(
            filename="", fileobj=target, mode="wb", mtime=0, compresslevel=6
        ) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for name, data in sorted(files.items()):
            entry = tarfile.TarInfo(f"{RAW}/{name}")
            entry.size = len(data)
            entry.mode = 0o644
            tar.addfile(entry, io.BytesIO(data))


def plugin(path, commit):
    folder = ROOT / "integrations/vim"
    content = (
        (folder / "README.md")
        .read_text()
        .replace(
            "../../tests/vim_smoke.vim",
            f"https://github.com/nazeeh111/LiveIndex/blob/{commit}/tests/vim_smoke.vim",
        )
    )
    files = {
        "README.md": content.encode(),
        "plugin/liveindex.vim": (folder / "plugin/liveindex.vim").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
    }
    with ZipFile(path, "x") as out:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            entry.compress_type = ZIP_DEFLATED
            out.writestr(entry, data)


def build(checkout, output):
    if git(ROOT, "status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("Build from a clean release checkout. Use .work/ for build products")
    commit = git(ROOT, "rev-parse", "HEAD")
    stamp = git(ROOT, "show", "-s", "--format=%ct", "HEAD")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError("Use a new output directory")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "hatchling",
            "build",
            "-d",
            str(output.resolve()),
        ],
        check=True,
        cwd=ROOT,
        env={**os.environ, "SOURCE_DATE_EPOCH": stamp},
    )
    files = dict(public_inputs(checkout))
    (output / VIDEO).write_bytes(files.pop(VIDEO))
    files["publication.json"] = RECORDS.read_bytes()
    files["SOURCE_COMMIT"] = f"{commit}\n".encode()
    files["README.md"] = (ROOT / "benchmarks/ARCHIVE.md").read_bytes()
    files["development/file-edits.json"] = (ROOT / "docs/results/file-edits.json").read_bytes()
    files["SHA256SUMS"] = checksums(files)
    archive(output / f"{RAW}.tar.gz", files)
    plugin(output / PLUGIN, commit)
    (output / REPORT).write_bytes((ROOT / "docs/results/explorer.html").read_bytes())
    if {p.name for p in output.iterdir()} != set(ASSETS):
        raise ValueError("Unexpected set of distribution files")
    manifest = checksums({name: (output / name).read_bytes() for name in ASSETS})
    (output / "SHA256SUMS").write_bytes(manifest)
    print(manifest.decode(), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Local checkout of the measurements commit")
    parser.add_argument(
        "output", type=Path, help="New directory, or a publication.json path with --record"
    )
    parser.add_argument(
        "--record",
        type=Path,
        metavar="SELECTION",
        help="Record selected public inputs for a new release",
    )
    parser.add_argument(
        "--stage", action="store_true", help="Screen a generated evidence directory"
    )
    args = parser.parse_args()
    if args.stage:
        stage(args.checkout, args.output)
    elif args.record:
        record(args.checkout, json.loads(args.record.read_text()), args.output)
    else:
        build(args.checkout, args.output)
