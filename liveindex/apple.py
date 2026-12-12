"""Opt-in local NaturalLanguage and Vision bridge. No network access or model download."""

from __future__ import annotations

import ctypes as ct
import hashlib
import json
import os
import platform
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np


def library_path():
    source = Path(__file__).with_name("native") / "Local.swift"
    key = hashlib.sha256(source.read_bytes() + platform.release().encode()).hexdigest()[:16]
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "liveindex"
    return source, cache / f"Local-{key}.dylib"


@lru_cache(maxsize=1)
def native():
    if platform.system() != "Darwin":
        raise RuntimeError("Apple NaturalLanguage and Vision require macOS")
    source, target = library_path()
    if not target.exists():
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent, ignore_cleanup_errors=True) as tmp:
            out = Path(tmp) / "Local.dylib"
            try:
                subprocess.run(
                    [
                        "/usr/bin/swiftc",
                        "-O",
                        "-emit-library",
                        "-module-cache-path",
                        str(target.parent / "modules"),
                        str(source),
                        "-o",
                        str(out),
                    ],
                    check=True,
                )
            except (OSError, subprocess.CalledProcessError) as exc:
                raise RuntimeError(
                    "A working Swift compiler is required for Apple search and OCR"
                ) from exc
            out.replace(target)
    lib = ct.CDLL(str(target))
    lib.li_vector.argtypes = [ct.c_char_p, ct.c_void_p]
    lib.li_extract.argtypes = [ct.c_char_p, ct.c_ssize_t, ct.c_int32]
    lib.li_extract.restype = ct.c_void_p
    lib.li_free.argtypes = [ct.c_void_p]
    lib.li_free.restype = None
    return lib


def recognize(raw, pdf=False):
    lib = native()
    ptr = lib.li_extract(raw, len(raw), int(pdf))
    if not ptr:
        raise RuntimeError("Document extraction failed")
    try:
        return json.loads(ct.string_at(ptr))
    finally:
        lib.li_free(ptr)


class Apple:
    """Uses the English sentence embedding already installed with macOS."""

    def __init__(self):
        self.lib = native()
        self.dimensions = self.lib.li_dimension()
        if not self.dimensions:
            raise RuntimeError("The English sentence embedding is unavailable on this Mac")
        self.fingerprint = f"apple-sentence-en/{self.lib.li_revision()}/{self.dimensions}/v1"

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.empty((len(texts), self.dimensions), dtype=np.float32)
        for row, text in zip(out, texts, strict=True):
            if self.lib.li_vector(text.encode(), row.ctypes.data):
                raise ValueError("NaturalLanguage did not return an embedding")
        return out
