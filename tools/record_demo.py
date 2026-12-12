"""Record a real, offline sample session for the release using Playwright's recorder."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def walkthrough(pw, url):
    browser = pw.chromium.launch(headless=True, executable_path=shutil.which("google-chrome"))
    size = {"width": 1440, "height": 900}
    context = browser.new_context(
        viewport=size, record_video_dir=".work/video", record_video_size=size
    )
    page = context.new_page()
    video = page.video
    page.goto(url)
    page.locator(".region").wait_for()
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(2100)
    page.get_by_role("button", name="Next passage in this file").click()
    expect(page.locator(".switcher")).to_contain_text("2 of")
    page.wait_for_timeout(1600)
    page.locator("#items button").filter(has_text="clock.py").first.click()
    page.locator(".line.focus").wait_for()
    page.wait_for_timeout(2100)
    page.locator("#query").fill("")
    page.locator("#query").press_sequentially("DRIFT_LIMIT", delay=125)
    page.locator("#mode").select_option("identifier")
    expect(page.locator(".line.focus mark")).to_have_text("DRIFT_LIMIT")
    page.wait_for_timeout(2200)
    page.locator('[data-view="sources"]').click()
    expect(page.locator("#heading")).to_have_text("Sources")
    page.wait_for_timeout(1600)
    page.locator("#detail").click()
    page.wait_for_timeout(2000)
    page.locator("#close").click()
    page.locator("#recent button").filter(has_text="Clock drift").first.click()
    page.locator("#mode").select_option("hybrid")
    page.locator(".region").wait_for()
    page.wait_for_timeout(1500)
    context.close()
    video.save_as("evidence/liveindex.webm")
    browser.close()


if __name__ == "__main__":
    Path("evidence").mkdir(exist_ok=True)
    with subprocess.Popen(["liveindex", "demo"], text=True, stdout=subprocess.PIPE) as process:
        try:
            address = process.stdout.readline().strip()
            assert address.startswith("http://127.0.0.1:")
            with sync_playwright() as playwright:
                walkthrough(playwright, address)
        finally:
            process.terminate()
            process.wait(timeout=10)
