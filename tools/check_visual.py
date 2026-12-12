"""Pin the optional CLIP model inputs and check the two published ONNX graphs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import onnxruntime as ort

REVISION = "6ef1ebc8b0766a7a8d11b146462c99cdf74dd22d"
CLIP = "Xenova/clip-vit-base-patch32"
FILES = {
    "tokenizer.json": None,
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
}


def download(path, url, digest):
    subprocess.run(
        [
            "curl",
            "--proto",
            "=https",
            "-fLsS",
            "--retry",
            "3",
            "--max-time",
            "240",
            url,
            "-o",
            str(path),
        ],
        check=True,
    )
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest is not None and digest != actual:
        raise ValueError(f"Unexpected digest for {path.name}: {actual}")
    return actual


if __name__ == "__main__":
    root = Path(".work/clip")
    root.mkdir(exist_ok=True, parents=True)
    report = {"sha": os.getenv("GITHUB_SHA"), "revision": REVISION, "models": {}}
    for name, digest in FILES.items():
        path = root / Path(name).name
        actual = download(path, f"https://huggingface.co/{CLIP}/resolve/{REVISION}/{name}", digest)
        details = {"bytes": path.stat().st_size, "sha256": actual}
        if name.endswith(".onnx"):
            model = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
            details["inputs"] = [(v.name, v.shape, v.type) for v in model.get_inputs()]
            details["outputs"] = [(v.name, v.shape) for v in model.get_outputs()]
        report["models"][name] = details
    Path("evidence/clip.json").write_text(json.dumps(report, indent=2) + "\n")
