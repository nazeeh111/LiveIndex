"""Offline, hash-checked MiniLM inference. Only the explicit fetch command uses a network."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

REPO = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FILES = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "onnx/model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
}


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def provision(directory, *, download=False):
    directory = Path(directory)
    manifest = {"repo": REPO, "revision": REVISION, "files": {}}
    for name, expected in FILES.items():
        target = directory / Path(name).name
        if not target.is_file() and download:
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
                temp = Path(output.name)
            try:
                subprocess.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--location",
                        "--retry",
                        "3",
                        "--max-time",
                        "240",
                        "--proto",
                        "=https",
                        f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}",
                        "-o",
                        str(temp),
                    ],
                    check=True,
                )
                if _digest(temp) != expected:
                    raise ValueError(f"Model checksum failed for {name}")
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        if not target.is_file() or _digest(target) != expected:
            raise ValueError(f"Missing or mismatched {name}. Provision a fresh MiniLM directory")
        manifest["files"][name] = {"sha256": expected, "bytes": target.stat().st_size}
    return manifest


class MiniLM:
    dimensions = 384
    fingerprint = f"minilm/{REVISION}/mean-256/float32-v1"

    def __init__(self, directory):
        self.directory = Path(directory)
        self.manifest = provision(directory)
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise RuntimeError("Install the neural extra to use MiniLM") from exc
        self.tokenizer = Tokenizer.from_file(str(self.directory / "tokenizer.json"))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(max_length=256)
        config = ort.SessionOptions()
        config.intra_op_num_threads = 1
        config.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(self.directory / "model.onnx"), config, providers=["CPUExecutionProvider"]
        )
        self.names = {i.name for i in self.session.get_inputs()}

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.empty((len(texts), self.dimensions), dtype=np.float32)
        for i in range(0, len(texts), 16):
            tokens = self.tokenizer.encode_batch(texts[i : i + 16])
            feed = {
                "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
                "token_type_ids": np.array([t.type_ids for t in tokens], dtype=np.int64),
                "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
            }
            hidden = self.session.run(None, {k: v for k, v in feed.items() if k in self.names})[0]
            mask = feed["attention_mask"].astype(np.float32)[:, :, None]
            out[i : i + len(tokens)] = (hidden * mask).sum(axis=1) / mask.sum(axis=1).clip(min=1)
        return out


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Download the two pinned MiniLM assets for offline use."
    )
    parser.add_argument("directory", type=Path)
    print(json.dumps(provision(parser.parse_args().directory, download=True), indent=2))
