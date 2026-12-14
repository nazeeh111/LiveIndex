"""Exercise the installed CLI, real loopback API and UI. Output only the fictional sample."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import expect, sync_playwright

from liveindex import Index, Source, sync

OUTPUT = Path("evidence")


def check(url):
    fields = urlsplit(url)
    endpoint = f"http://{fields.netloc}/api/status"
    with urlopen(
        Request(endpoint, headers={"Authorization": "Bearer " + fields.fragment}), timeout=8
    ) as r:
        assert json.load(r)["demo"]
    report = {"sha": os.getenv("GITHUB_SHA"), "pages": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=shutil.which("google-chrome"))
        for iteration, (width, height) in enumerate([(1440, 900), (768, 1024), (390, 844)]):
            context = browser.new_context(
                viewport={"width": width, "height": height}, device_scale_factor=1
            )
            page = context.new_page()
            errors = []
            external = []
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
            page.on(
                "request",
                lambda r, external=external: (
                    external.append(r.url)
                    if urlsplit(r.url).scheme in ("http", "https")
                    and urlsplit(r.url).hostname != "127.0.0.1"
                    else None
                ),
            )
            page.on(
                "response",
                lambda r, errors=errors: (
                    errors.append(f"{r.status} {urlsplit(r.url).path}") if r.status >= 400 else None
                ),
            )
            page.on(
                "console",
                lambda m, errors=errors: errors.append(m.text[:200]) if m.type == "error" else None,
            )
            page.goto(url)
            try:
                page.locator(".page img").wait_for(state="attached", timeout=8000)
                page.locator(".page img").evaluate("img => img.decode()")
            except BrowserTimeout as exc:
                raise AssertionError(
                    (width, errors, page.locator("body").inner_text()[:430])
                ) from exc
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.fonts.check('14px \"IBM Plex Sans\"')")
            assert page.locator("#items button").count() > 2
            page.screenshot(path=str(OUTPUT / f"workbench-{width}.png"))
            if width == 390:
                page.locator("#items button").first.click()
                page.locator(".region").wait_for()
                page.screenshot(path=str(OUTPUT / "workbench-scan.png"))
            region = page.locator(".region").bounding_box()
            image = page.locator(".page img").bounding_box()
            assert (
                region
                and image
                and abs((region["y"] - image["y"]) / image["height"] - 0.129) < 0.015
            )
            assert "Page 2" in page.locator("#location").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.locator("#zoom").click()
            expect(page.locator(".page.enlarged")).to_have_count(1)
            page.locator("#zoom").click()
            page.get_by_role("button", name="Next passage in this file").click()
            expect(page.locator(".switcher")).to_contain_text("2 of")
            if width == 390:
                page.locator("#back").click()
            page.locator("#group").click()
            expect(page.locator("#group")).to_have_attribute("aria-pressed", "false")
            page.locator("#mode").select_option("identifier")
            page.locator("#query").fill("DRIFT_LIMIT")
            page.get_by_role("button", name="Search", exact=True).last.click()
            expect(page.locator("#items .rowTitle strong").first).to_have_text("clock.py")
            page.locator("#items button").first.click()
            page.locator(".line.focus mark").wait_for()
            assert page.locator(".line.focus mark").inner_text() == "DRIFT_LIMIT"
            if width == 1440:
                page.screenshot(path=str(OUTPUT / "workbench-code.png"))
            page.locator("#add").click()
            page.locator("dialog input").fill("shelf")
            page.locator("dialog textarea").fill("<b>unique_query</b>")
            page.get_by_role("button", name="Save note").click()
            expect(page.locator("#sourceName")).to_have_text("shelf")
            page.locator(".line.focus").filter(has_text="unique_query").wait_for()
            assert (
                page.locator(".line.focus").get_by_text("<b>unique_query</b>", exact=True).count()
                == 1
            )
            page.locator("#edit").click()
            page.get_by_role("button", name="Delete note").click()
            page.get_by_role("button", name="Confirm deletion").click()
            expect(page.locator("#version")).to_have_text(f"Revision {3 + 2 * iteration}")
            if width <= 940:
                page.locator("#menu").click()
            page.locator('[data-view="search"]').click()
            page.locator("#query").fill("unique_query")
            page.locator("#query").press("Enter")
            page.get_by_text("No matches", exact=True).wait_for()
            assert not errors, errors
            assert not external, "Unexpected network request"
            report["pages"].append(
                {
                    "width": width,
                    "height": height,
                    "verified": ["scan", "code", "note", "delete", "offline"],
                }
            )
            context.close()
        report["external_writer"] = check_external_writer(browser)
        report["chromium"] = browser.version
        browser.close()
    return report


def check_external_writer(browser):
    """Use an independent database handle and the real workbench in write mode."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        collection = root / "files"
        collection.mkdir()
        backing = collection / "sample.py"
        backing.write_text("def tide_reading(): pass")
        db = Index(root / "collection.db")
        assert sync(db, collection)["revision"] == 1
        command = ["liveindex", "--db", str(db.path), "serve", "--write"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as server:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                page.goto(server.stdout.readline().strip())
                expect(page.locator("#version")).to_have_text("Revision 1")
                expect(page.locator("#gapCount")).to_have_text("0")
                # External ingestion goes from healthy to incomplete and back again.
                bad = collection / "missing.txt"
                bad.write_bytes(b"\xff")
                assert len(sync(db, collection)["gaps"]) == 1
                page.locator('[data-view="search"]').click()
                page.locator("#mode").select_option("identifier")
                page.locator("#query").fill("tide_reading")
                page.locator("#query").press("Enter")
                expect(page.locator("#version")).to_have_text("Revision 2")
                expect(page.locator("#message")).to_contain_text("1 source gap")
                expect(page.locator("#gapCount")).to_have_text("1")
                page.locator('[data-view="gaps"]').click()
                expect(page.locator("#items")).to_contain_text("missing.txt")
                bad.write_text("now readable")
                assert not sync(db, collection)["gaps"]
                page.locator('[data-view="gaps"]').click()
                expect(page.locator("#version")).to_have_text("Revision 3")
                expect(page.locator("#gapCount")).to_have_text("0")
                expect(page.locator("#items")).to_contain_text("No reported gaps")

                # Exact keys can differ only by spaces. Reopening or deleting either
                # must preserve its neighbor. Browser textareas normalize CRLF.
                original = "\r\n" + "x" * 1051 + "\r\nmatch_note"
                assert (
                    db.apply([Source.text(" alpha ", original), Source.text("alpha", "other_note")])
                    == 4
                )
                page.locator('[data-view="search"]').click()
                page.locator("#query").fill("match_note")
                page.locator("#query").press("Enter")
                expect(page.locator(".line.focus mark")).to_have_text("match_note")
                page.locator("#edit").click()
                expect(page.locator("dialog textarea")).to_have_value(
                    original.replace("\r\n", "\n")
                )
                page.get_by_role("button", name="Save note").click()
                expect(page.locator("dialog")).not_to_be_visible()
                assert db.revision == 4
                expect(page.locator("#heading")).to_have_text("Sources")
                expect(page.locator("#sourceName")).to_have_attribute("title", " alpha ")
                page.locator("#edit").click()
                page.locator("dialog textarea").fill("revised_note")
                page.get_by_role("button", name="Save note").click()
                expect(page.locator("#version")).to_have_text("Revision 5")
                expect(page.locator(".line.focus")).to_contain_text("revised_note")
                assert db.search("other_note", mode="literal").hits[0].key == "alpha"
                assert db.search("revised_note", mode="literal").hits[0].key == " alpha "
                page.locator("#edit").click()
                page.get_by_role("button", name="Delete note").click()
                page.get_by_role("button", name="Confirm deletion").click()
                expect(page.locator("#version")).to_have_text("Revision 6")
                assert not db.search("revised_note", mode="literal").hits
                assert db.search("other_note", mode="literal").hits[0].key == "alpha"
                assert db.check(deep=True) == 6

                # The spaces are part of the quotation. A trimmed search would
                # also return "compact" and open the first operator on each line.
                db.apply(
                    [Source.text("compact", "a==b"), Source.text("mixed", "a==b, then a == b")]
                )
                query = page.locator("#query")
                query.fill("")
                page.locator("#mode").select_option("literal")
                query.fill(" == ")
                query.press("Enter")
                expect(page.locator("#sourceName")).to_have_text("mixed")
                expect(page.locator("#items .row")).to_have_count(1)
                expect(page.locator("#location")).to_contain_text("Column 13")
                assert page.locator(".line.focus mark").text_content() == " == "
                query.fill("   ")
                query.press("Enter")
                expect(page.locator("#items")).to_contain_text("Search your collection")
                expect(page.locator("#items .row")).to_have_count(0)
                assert not errors, errors
                return [
                    "gap appeared",
                    "gap cleared",
                    "exact note key",
                    "CRLF round trip",
                    "delete isolated",
                    "literal boundary spaces",
                ]
            finally:
                page.close()
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    OUTPUT.mkdir(exist_ok=True)
    with subprocess.Popen(["liveindex", "demo"], stdout=subprocess.PIPE, text=True) as process:
        try:
            local_url = process.stdout.readline().strip()
            assert local_url.startswith("http://127.0.0.1:")
            verification = check(local_url)
            (OUTPUT / "workbench.json").write_text(json.dumps(verification, indent=2) + "\n")
        finally:
            process.terminate()
            process.wait(timeout=10)
