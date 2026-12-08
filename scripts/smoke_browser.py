"""Optional local Playwright smoke exercise; the app itself has no dependencies."""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--hosted", action="store_true", help="Exercise the Vercel ASGI path without Postgres")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as directory:
        argv = [sys.executable, "reviewgate.py", "--port", "0", "--review-db", str(Path(directory) / "audit.sqlite3")]
        if args.hosted:
            argv = [sys.executable, "-m", "uvicorn", "app:app", "--port", "0"]
        server = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  env={**os.environ, "DATABASE_URL": "", "REVIEWGATE_SESSION_SECRET": ""})
        try:
            url = next(match.group() for line in server.stdout if (match := re.search(r"http://127\.0\.0\.1:\d+", line)))
            with sync_playwright() as pw:
                executable = os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
                browser = pw.chromium.launch(executable_path=executable)
                page = browser.new_page(viewport={"width": 1280, "height": 1000})
                errors = []
                writes = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: writes.append(request.url) if request.method == "POST" else None)
                page.goto(url)
                expect(page.locator("#coverage")).to_have_text("66.8%")
                expect(page.locator("#accuracy")).to_have_text("96.6%")
                expect(page.locator("#curve path")).to_have_count(2)
                if args.screenshot:
                    page.screenshot(path=args.screenshot, full_page=True)
                page.get_by_role("button", name="Auto-route all").click()
                expect(page.locator("#coverage")).to_have_text("100.0%")
                expect(page.locator("#urgent-misses")).to_have_text("17")
                page.locator("#filter").select_option("error")
                expect(page.locator("#page-summary")).to_have_text("1–6 of 28")
                page.locator("#ticket-list button").nth(1).click()
                expect(page.locator("#receipt")).to_contain_text("simulated reference")
                page.get_by_role("button", name="Next tickets").click()
                expect(page.locator("#page-summary")).to_have_text("7–12 of 28")
                page.get_by_role("button", name="Validation policy").click()
                page.locator("#filter").select_option("review")
                expect(page.locator("#receipt")).to_contain_text("Send to human review")
                expect(page.locator("#receipt")).to_contain_text("reference hidden")
                page.get_by_role("button", name="Record review").click()
                expect(page.locator("#review-status")).to_contain_text("recorded as")
                expect(page.locator("#audit-count")).to_have_text("1 recorded")
                expect(page.locator("#coverage")).to_have_text("66.8%")
                route = page.get_by_role("combobox",name="Final route")
                route.select_option(index=1)
                page.get_by_label("Reason (required for override)").fill("Reproduced in two stores")
                page.get_by_role("button", name="Record review").click()
                expect(page.locator("#audit-count")).to_have_text("2 recorded")
                page.reload()
                expect(page.locator("#audit-count")).to_have_text("2 recorded")
                page.locator("#filter").select_option("reviewed")
                expect(page.locator("#page-summary")).to_have_text("1–2 of 2")
                expect(page.locator("#receipt")).to_contain_text("Recorded human route")
                page.get_by_text("Review audit").click()
                expect(page.locator("#audit-list")).to_contain_text("Reproduced in two stores")
                page.locator("#review-budget").press("Home")
                expect(page.locator("#cost-cutoff")).to_have_text("50%")
                page.get_by_role("button", name="Apply to test dashboard").click()
                expect(page.locator("#coverage")).to_have_text("100.0%")
                page.locator("#threshold").press("End")
                expect(page.locator("#threshold-value")).to_have_text("99%")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if args.hosted:
                    assert not writes, writes
                    expect(page.locator("#audit-storage")).to_contain_text("Browser-only mode")
                    another = browser.new_page()
                    another.goto(url)
                    expect(another.locator("#lab")).to_be_visible()
                    expect(another.locator("#audit-count")).to_have_text("0 recorded")
                    another.close()
                else:
                    assert len(writes) == 2, writes
                assert not errors, errors
                browser.close()
                print("Chromium: chart, queue, review accept/override, reload persistence, budget policy and mobile layout passed.")
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    main()
