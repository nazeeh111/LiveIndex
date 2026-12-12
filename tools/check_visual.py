"""Functional check on two CC0 photographs from scikit-image, with no text or filenames on the pages."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from liveindex.clip import Clip, provision
from liveindex.ingest import sync, verified_bytes
from liveindex.visual import VisualIndex

PIN = "441fe68b95a86d4ae2a351311a0c39a4232b6521"
FILES = {
    "chelsea": "596aa1e7cb875eb79f437e310381d26b338a81c2da23439704a73c4651e8c4bb",
    "coffee": "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7",
}
WORK = Path(".work/visual-check")


def fixture(target, names):
    canvas = Canvas(str(target), pagesize=(450, 300), invariant=True)
    for name in names:
        image = Image.open(WORK / f"{name}.png").convert("RGB")
        canvas.drawImage(ImageReader(image), 0, 0, width=450, height=300)
        canvas.showPage()
    canvas.save()


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    model = WORK / "model"
    manifest = provision(model, download=True)
    for name, digest in FILES.items():
        target = WORK / f"{name}.png"
        if not target.is_file():
            subprocess.run(
                [
                    "curl",
                    "--proto",
                    "=https",
                    "-fsSL",
                    "--retry",
                    "3",
                    f"https://raw.githubusercontent.com/scikit-image/scikit-image/{PIN}/skimage/data/{name}.png",
                    "-o",
                    str(target),
                ],
                check=True,
            )
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected digest for {name}")
    folder = WORK / "collection"
    folder.mkdir(exist_ok=True)
    document = folder / "album.pdf"
    index = VisualIndex(WORK / "data.db", vision=Clip(model))
    outcomes = []
    for order in (["chelsea", "coffee"], ["coffee", "chelsea"]):
        fixture(document, order)
        status = sync(index, folder)
        assert index.status()["visual_pages"] == 2
        for query, name in [
            ("a photo of a tabby cat", "chelsea"),
            ("a cup of coffee on a saucer", "coffee"),
        ]:
            result = index.search(query, mode="visual", k=2)
            hit = result.hits[0]
            assert hit.page == 1 + order.index(name), (query, name, order, hit.page)
            assert verified_bytes(index, hit.chunk, result.revision)[2] == document.read_bytes()
            outcomes.append(
                {
                    "question": query,
                    "expected": name,
                    "pages": order,
                    "page": hit.page,
                    "scores": [r.score for r in result.hits],
                    "digest": hit.digest,
                    "revision": status["revision"],
                    "ocr_gaps": len(status["gaps"]),
                }
            )
        assert index.check(deep=True) == result.revision
    index.rebuild()
    assert index.search("a tabby cat", mode="visual", k=1).hits[0].page == 2
    before = index.status()
    index.delete(str(document.resolve()))
    assert not index.search("a cup of coffee", mode="visual").hits
    assert index.status()["visual_bytes"] == 0
    return {
        "sha": os.getenv("GITHUB_SHA"),
        "revision": PIN,
        "files": FILES,
        "models": manifest,
        "visual_bytes": before["visual_bytes"],
        "outcomes": outcomes,
        "after_delete": 0,
    }


if __name__ == "__main__":
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/clip.json").write_text(json.dumps(main(), indent=2) + "\n")
