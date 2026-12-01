"""Serve the dashboard locally and save a full-page screenshot with Playwright.

Usage: python screenshot.py [output.png] [URL]   (default: screenshot.png of the local copy; pass the live URL to capture GitHub Pages)
Fails (exit 1) if the page logs a JS error or the charts do not render.
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "screenshot.png")

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


handler = functools.partial(Quiet, directory=str(ROOT))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = sys.argv[2] if len(sys.argv) > 2 else f"http://127.0.0.1:{srv.server_address[1]}/index.html"

errors = []
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1320, "height": 900}, device_scale_factor=1, color_scheme="light")
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    try:
        page.wait_for_selector("body[data-ready='1']", state="attached", timeout=60000)
    except Exception:
        print("page did not finish loading; errors:", errors, page.inner_text("#global-warn"))
        raise
    page.wait_for_timeout(1500)
    n = page.locator(".js-plotly-plot").count()
    stamp = page.inner_text(".stamps")
    page.screenshot(path=str(OUT), full_page=True)
    b.close()
srv.shutdown()
print(f"{url} | charts rendered: {n}/8 | {stamp.strip()} | saved {OUT.name}")
if errors or n != 8:
    print("ERRORS:", errors)
    sys.exit(1)
