"""Verify an installed workbench's OpenAPI document and exercise every operation."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

from liveindex import Index, __version__
from liveindex.demo import scan


def exercise(url, root):
    origin, key = url.split("#", 1)
    with urlopen(origin + "static/openapi.json", timeout=10) as response:
        spec = json.load(response)
    validate(spec)
    assert spec["info"]["version"] == __version__
    events = []

    def conforms(data, schema):
        Draft202012Validator({"components": spec["components"], **schema}).validate(data)

    def call(route, body=None, *, params=None, expected=200, auth=True):
        method = "post" if body is not None else "get"
        operation = spec["paths"]["/api/" + route][method]
        target = origin + "api/" + route
        headers = {"Authorization": "Bearer " + key} if auth else {}
        payload = None
        if body is not None:
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            conforms(body, schema)
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if params:
            target += "?" + urlencode(params)
        try:
            response = urlopen(Request(target, data=payload, headers=headers), timeout=30)
        except HTTPError as error:
            response = error
        with response:
            assert response.status == expected, (route, response.status)
            raw = response.read()
            if expected == 200:
                description = operation["responses"]["200"]
            else:
                description = spec["components"]["responses"]["Problem"]
            mime = response.headers.get_content_type()
            schema = description["content"][mime]["schema"]
            if mime == "application/json":
                obj = json.loads(raw)
                conforms(obj, schema)
            else:
                assert raw and schema["format"] == "binary"
                obj = raw
            events.append({"operation": operation["operationId"], "status": expected, "mime": mime})
            return obj

    call("status", expected=401, auth=False)
    status = call("status")
    assert status["writable"] and status["revision"] == 1
    catalog = call("sources", params={"limit": 1})
    assert catalog["next"] == 1
    answer = call("search", {"query": "Clock drift", "mode": "literal"})
    hit = next(h for h in answer["hits"] if h["kind"] == "pdf")
    locator = {"chunk": hit["chunk"], "revision": answer["revision"]}
    assert call("source", params=locator)["page"] == 2
    assert call("page", params=locator).startswith(b"\x89PNG")
    assert hashlib.sha256(call("original", params=locator)).hexdigest() == hit["digest"]
    note = {"expected_revision": 1, "upserts": [{"key": "log", "text": "A precise event"}]}
    assert call("changes", note)["revision"] == 2
    call("changes", note, expected=409)
    call("source", params=locator, expected=409)
    assert call("changes", {"expected_revision": 2, "delete": ["log"]})["revision"] == 3
    assert not call("search", {"query": "precise event", "mode": "literal"})["hits"]
    (root / "case.py").write_text("def sample_api(): pass")
    imports = call("sync", {})
    assert imports["processed"] == 1 and not imports["gaps"]
    assert call("maintenance", {"action": "rebuild"})["revision"] == 4
    assert not call("maintenance", {"action": "compact"})["busy"]
    assert {x["operation"] for x in events if x["status"] == 200} == {
        item["operationId"] for path in spec["paths"].values() for item in path.values()
    }
    return {"commit": os.environ.get("GITHUB_SHA"), "openapi": spec["openapi"], "events": events}


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        base = Path(directory)
        root = base / "files"
        root.mkdir()
        index = Index(base / "index.db")
        assert scan(index) == 1
        with subprocess.Popen(
            ["liveindex", "--db", str(index.path), "serve", "--write", "--collection", str(root)],
            stdout=subprocess.PIPE,
            text=True,
        ) as process:
            try:
                report = exercise(process.stdout.readline().strip(), root)
            finally:
                process.terminate()
                process.wait(timeout=10)
        assert index.check(deep=True) == 4
        Path("evidence").mkdir(exist_ok=True)
        Path("evidence/contract.json").write_text(json.dumps(report, indent=2) + "\n")
