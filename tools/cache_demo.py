"""Precompute only the included fieldbook. Reproducible with the pinned OCR backend."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from liveindex import Index, Part
from liveindex.media import extract_visual, render

package = Path(__file__).resolve().parents[1] / "liveindex"
manual = package / "sample" / "North pier fieldbook.pdf"
output = package / "demo_data"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--from-index", type=Path, help="Read a real prior extraction of the identical file"
    )
    args = parser.parse_args()
    raw = manual.read_bytes()
    digest = sha256(raw).hexdigest()
    if args.from_index:
        index = Index(args.from_index)
        with index._snapshot() as (db, _):
            parts = [
                Part(text, page=page, box=tuple(json.loads(box)) if box else None)
                for page, text, box in db.execute(
                    "SELECT page,body,box FROM chunks JOIN sources USING(key) WHERE digest=? AND issue IS NULL ORDER BY id",
                    (digest,),
                )
            ]
    else:
        parts, issues = extract_visual(raw, "pdf")
        if issues:
            raise RuntimeError(issues)
    assert {p.page for p in parts} == {1, 2}
    assert any(p.page == 2 and "Clock drift" in p.text and p.box for p in parts)
    output.mkdir(exist_ok=True)
    for page in (1, 2):
        (output / f"{page}.png").write_bytes(render(raw, "pdf", page, pixels=1400))
    (output / "scan.json").write_text(
        json.dumps(
            {"sha256": digest, "parts": [asdict(p) for p in parts]}, ensure_ascii=False, indent=2
        )
        + "\n"
    )
    print(len(parts), "regions beneath", digest)


if __name__ == "__main__":
    main()
