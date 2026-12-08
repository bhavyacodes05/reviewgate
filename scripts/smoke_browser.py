"""Optional local Playwright smoke exercise; the app itself has no dependencies."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with subprocess.Popen([sys.executable, "reviewgate.py", "--port", "0"], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as server:
        try:
            url = re.search(r"http://\S+", server.stdout.readline()).group()
            with sync_playwright() as pw:
                executable = os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
                browser = pw.chromium.launch(executable_path=executable)
                page = browser.new_page(viewport={"width": 1280, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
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
                page.locator("#threshold").press("End")
                expect(page.locator("#threshold-value")).to_have_text("99%")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
                browser.close()
                print("Chromium: presets, chart, queue filter, receipt, paging, slider and mobile layout passed.")
        finally:
            server.terminate()
            server.wait(timeout=5)


if __name__ == "__main__":
    main()
