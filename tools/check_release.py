"""Verify release artifacts against the checkout and optionally re-score their raw events."""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from distribute import (
    ASSETS,
    PLUGIN,
    RAW,
    RECORDS,
    REPORT,
    ROOT,
    SRC,
    VERSION,
    VIDEO,
    WHEEL,
    checksums,
    git,
    sha,
)


def clean(name):
    item = PurePosixPath(name)
    if item.is_absolute() or ".." in item.parts or "\\" in name or not item.parts:
        raise ValueError(f"Unsafe member {name!r}")
    if item.name.startswith(".env") or any(
        part in (".git", ".work", ".venv", "__pycache__") for part in item.parts
    ):
        raise ValueError("Unexpected private or generated content")
    if item.suffix in {".db", ".sqlite", ".dylib", ".log", ".pyc", ".onnx", ".so"}:
        raise ValueError(f"Unexpected binary or runtime file {name!r}")


def untar(path, prefix):
    files = {}
    with tarfile.open(path, "r:gz") as archive:
        for entry in archive:
            clean(entry.name)
            if not entry.name.startswith(prefix + "/") or not entry.isfile():
                raise ValueError(f"Unexpected member {entry.name}")
            name = entry.name[len(prefix) + 1 :]
            if name in files:
                raise ValueError(f"Duplicate {name}")
            files[name] = archive.extractfile(entry).read()
    return files


def unzip(path):
    files = {}
    with ZipFile(path) as z:
        for name in z.namelist():
            clean(name)
            if name in files or z.getinfo(name).is_dir():
                raise ValueError(f"Unexpected archive member {name}")
            files[name] = z.read(name)
    return files


def package(folder):
    wheel = unzip(folder / WHEEL)
    dist = f"liveindex-{VERSION}.dist-info/"
    record = dist + "RECORD"
    entries = list(csv.reader(io.StringIO(wheel[record].decode())))
    assert len(entries) == len(wheel)
    assert {r[0] for r in entries} == set(wheel)
    for name, digest, length in entries:
        if name != record:
            content = wheel[name]
            raw_digest = base64.urlsafe_b64encode(bytes.fromhex(sha(content))).rstrip(b"=").decode()
            assert digest == "sha256=" + raw_digest and int(length) == len(content)
    assert (
        b"liveindex = liveindex.cli:main" in wheel[dist + "entry_points.txt"]
        or b"liveindex=liveindex.cli:main" in wheel[dist + "entry_points.txt"]
    )
    tracked = set(git(ROOT, "-c", "core.quotepath=false", "ls-files", "liveindex").splitlines())
    assert {n for n in wheel if not n.startswith(dist)} == tracked
    for name in tracked:
        assert wheel[name] == (ROOT / name).read_bytes(), name
    for name in ("LICENSE", "NOTICE"):
        assert wheel[dist + "licenses/" + name] == (ROOT / name).read_bytes()
    source = untar(folder / SRC, f"liveindex-{VERSION}")
    roots = {
        "liveindex",
        "benchmarks",
        "tools",
        "tests",
        "examples",
        "docs",
        "integrations",
        ".github",
        ".gitignore",
        "pyproject.toml",
        "README.md",
        "LICENSE",
        "NOTICE",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CHANGELOG.md",
    }
    expected = {
        n
        for n in git(ROOT, "-c", "core.quotepath=false", "ls-files").splitlines()
        if n.split("/")[0] in roots
    }
    assert set(source) == expected | {"PKG-INFO"}, (set(source) - expected, expected - set(source))
    for name in expected:
        assert source[name] == (ROOT / name).read_bytes(), name
    vim = unzip(folder / PLUGIN)
    assert set(vim) == {"plugin/liveindex.vim", "README.md", "LICENSE"}
    assert (
        vim["plugin/liveindex.vim"] == (ROOT / "integrations/vim/plugin/liveindex.vim").read_bytes()
    )
    assert vim["LICENSE"] == (ROOT / "LICENSE").read_bytes()
    revision = git(ROOT, "rev-parse", "HEAD")
    expected_link = f"https://github.com/nazeeh111/LiveIndex/blob/{revision}/tests/vim_smoke.vim"
    assert (
        vim["README.md"]
        == (ROOT / "integrations/vim/README.md")
        .read_text()
        .replace("../../tests/vim_smoke.vim", expected_link)
        .encode()
    )
    assert (folder / REPORT).read_bytes() == (ROOT / "docs/results/explorer.html").read_bytes()
    assert b"__LIVEINDEX_DATA__" not in (folder / REPORT).read_bytes()
    print(
        f"{len(tracked)} wheel payloads, {len(expected)} source files and the Vim plugin match the checkout"
    )


def evidence(folder, commit):
    files = untar(folder / f"{RAW}.tar.gz", RAW)
    sums = files.pop("SHA256SUMS")
    assert checksums(files) == sums
    assert files.pop("SOURCE_COMMIT") == f"{commit}\n".encode()
    assert files.pop("README.md") == (ROOT / "benchmarks/ARCHIVE.md").read_bytes()
    assert (
        files.pop("development/file-edits.json")
        == (ROOT / "docs/results/file-edits.json").read_bytes()
    )
    assert files.pop("publication.json") == RECORDS.read_bytes()
    spec = json.loads(RECORDS.read_text())
    expected = spec["files"]
    assert set(files) == set(expected) - {VIDEO}
    for name, data in files.items():
        assert sha(data) == expected[name]["sha256"], name
    assert sha((folder / VIDEO).read_bytes()) == expected[VIDEO]["sha256"]
    print(f"{len(files)} archived input files and the demonstration match the publication record")
    return files


SCORE_FILES = {
    f"{suite}/{name}"
    for suite in ("replay", "questions", "pacing", "shipping")
    for name in ("scores.json", "per-seed.csv", "pooled.csv", "provenance.csv", "workloads.csv")
} | {
    "interactive/scores.json",
    "interactive/per-seed.csv",
    "memory.csv",
    "coverage.json",
    "energy.csv",
    "explorer.html",
    "scorecards.md",
}


def compare_reports(reports, reference=ROOT / "docs/results"):
    files = {item.relative_to(reports).as_posix() for item in reports.rglob("*") if item.is_file()}
    if files != SCORE_FILES:
        raise ValueError(f"Unexpected or missing score outputs: {sorted(files ^ SCORE_FILES)}")
    for name in sorted(files):
        if (reports / name).read_bytes() != (reference / name).read_bytes():
            raise ValueError(f"Different scores in {name}")


def rescore(raw, reconstruct):
    reports = raw.parent / "scores"
    reports.mkdir(exist_ok=False)
    options = ["--reconstruct"] if reconstruct else []
    checks = [
        ("report", "replay", [], "replay"),
        ("report", "questions", ["--questions"], "questions"),
        ("report", "pacing", ["--pacing"], "pacing"),
        ("report", "shipping", ["--shipping"], "shipping"),
        ("interactive_report", "interactive", [], "interactive"),
        ("memory_report", "memory", [], "memory.csv"),
        ("energy", "energy", [], "energy.csv"),
    ]
    for script, directory, flags, target in checks:
        command = [
            sys.executable,
            "-m",
            "benchmarks." + script,
            str((raw / directory).resolve()),
            *flags,
            "--report" if script == "energy" else "--output",
            str((reports / target).resolve()),
            *options,
        ]
        subprocess.run(command, cwd=ROOT, check=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.coverage",
            str(raw.resolve()),
            "--output",
            str((reports / "coverage.json").resolve()),
        ],
        cwd=ROOT,
        check=True,
    )
    subprocess.run(
        [sys.executable, str(ROOT / "tools/results.py"), str(reports.resolve())], check=True
    )
    compare_reports(reports)
    print("Reproduced all tables and the offline chart from the release archive")


def check(folder, *, extract=None, replay=False, reconstruct=False):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    if {p.name for p in folder.iterdir()} != {*ASSETS, "SHA256SUMS"}:
        raise ValueError("Expected the complete release including SHA256SUMS")
    assert (
        checksums({name: (folder / name).read_bytes() for name in ASSETS})
        == (folder / "SHA256SUMS").read_bytes()
    )
    commit = git(ROOT, "rev-parse", "HEAD")
    print("Verified release checksums for", commit)
    package(folder)
    files = evidence(folder, commit)
    if extract:
        extract.mkdir(exist_ok=False, parents=True)
        for name, data in files.items():
            file = extract / name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(data)
    if replay or reconstruct:
        if not extract:
            raise ValueError("--rescore and --reconstruct require --extract into a fresh directory")
        rescore(extract, reconstruct)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--extract", type=Path)
    ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--reconstruct", action="store_true")
    args = ap.parse_args()
    check(args.folder, extract=args.extract, replay=args.rescore, reconstruct=args.reconstruct)
