"""Checks on what can leave a measurement job and count as a verified release."""

import gzip
import json
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def test_all_evidence_checked_before_any_staged(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    from distribute import stage

    source = tmp_path / "evidence"
    destination = tmp_path / "staged"
    source.mkdir()
    (source / "concurrency.json").write_text('{"revisions":240}')
    extra = source / "profile.json"
    extra.write_text(json.dumps({"path": "/Users/fixture/notes.txt"}))
    with pytest.raises(ValueError, match="private"):
        stage(source, destination)
    assert not destination.exists()
    extra.unlink()
    trace = source / "smoke-portable-7-manifest.jsonl.gz"
    trace.write_bytes(gzip.compress(json.dumps({"documents": [{"text": "nonpublic"}]}).encode()))
    with pytest.raises(ValueError, match="metadata"):
        stage(source, destination)
    assert not destination.exists()
    trace.unlink()
    extra.symlink_to("concurrency.json")
    with pytest.raises(ValueError, match="ordinary"):
        stage(source, destination)
    extra.unlink()
    stage(source, destination)
    assert list(destination.iterdir()) == [destination / "concurrency.json"]


def test_only_complete_fresh_reports_pass(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    from check_release import SCORE_FILES, compare_reports, rescore

    reports = tmp_path / "scores"
    reference = tmp_path / "record"
    for location in (reference, reports):
        for item in SCORE_FILES:
            path = location / item
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(item)
    compare_reports(reports, reference)
    with pytest.raises(FileExistsError):
        rescore(tmp_path / "raw", False)
    (reports / "questions/pooled.csv").unlink()
    with pytest.raises(ValueError, match="missing"):
        compare_reports(reports, reference)
    (reports / "questions/pooled.csv").write_text("other")
    with pytest.raises(ValueError, match="Different"):
        compare_reports(reports, reference)


def test_repeated_reference_reports_order_and_membership_separately(tmp_path):
    from benchmarks.coverage import compare_references

    def save(name, ids, model):
        path = tmp_path / name
        ranking = {
            "epoch": 2,
            "index": 0,
            "revision": 1,
            "top": ids,
            "scores": [0.5] * len(ids),
        }
        info = {"model": model, "trace": "same", "shape": [20, 384]}
        path.write_bytes(gzip.compress((json.dumps(ranking) + "\n" + json.dumps(info)).encode()))
        return path

    left = save("base", list(range(10)), "one")
    reordered = save("order", list(reversed(range(10))), "one")
    changed = save("set", list(range(1, 11)), "one")
    another = save("other", list(range(10)), "two")
    differences = compare_references(left, reordered)
    assert differences["different_orders"] == 1
    assert differences["different_sets"] == 0
    assert compare_references(left, changed)["different_sets"] == 1
    with pytest.raises(ValueError, match="different trace, model"):
        compare_references(left, another)
