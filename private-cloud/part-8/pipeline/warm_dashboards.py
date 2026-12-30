"""Warm Superset's cache for the public "Today in weather history" dashboard: open its default view (no shared location,
no click: Central Park) with force=true, the way a visitor's browser asks for it, so every chart's query reruns and its
fresh result lands in Superset's cache under the same key a visitor's request will use. Superset's own warm-up API
can't do this here: for these charts it needs a saved query context, which charts built through the REST API don't have.

Run by the dashboards-warm CronJob (35-dashboards-warm.yaml) a few minutes after each today job. Exits non-zero if a
chart request fails or not every chart answered, so a broken warm-up shows in the CronJob's history.
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DASHBOARDS_URL", "https://dashboards.pradeepr.cloud")
PATHS = os.environ.get("WARM_PATHS", "/superset/dashboard/today/?standalone=1&force=true").split()
TIMEOUT_S = int(os.environ.get("WARM_TIMEOUT_S", "240"))

failed = 0
with sync_playwright() as p:
    browser = p.chromium.launch()
    for path in PATHS:
        page = browser.new_page(viewport={"width": 1500, "height": 3200})
        sent, done, bad = set(), set(), []

        def on_request(r):
            if "/api/v1/chart/data" in r.url or "/superset/explore_json" in r.url:
                sent.add(r)

        def on_response(r):
            if r.request in sent:
                done.add(r.request)
                if r.status >= 400:
                    bad.append(f"{r.status} {r.url[:120]}")

        page.on("request", on_request)
        page.on("response", on_response)
        page.on("requestfailed", lambda r: bad.append(f"failed {r.url[:120]} {r.failure}") if r in sent else None)
        t0 = time.time()
        page.goto(BASE + path)
        # wait until chart requests have started and every one has answered (or the timeout)
        while time.time() - t0 < TIMEOUT_S:
            page.wait_for_timeout(2000)
            if sent and len(done) >= len(sent) and time.time() - t0 > 20:
                break
        took = time.time() - t0
        print(f"{path}: {len(done)}/{len(sent)} chart requests answered in {took:.0f} s" + (f"; errors: {bad}" if bad else ""))
        if bad or not sent or len(done) < len(sent):
            failed += 1
        page.close()
    browser.close()
sys.exit(1 if failed else 0)
