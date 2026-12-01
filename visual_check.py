#!/usr/bin/env python3
"""Playwright visual/console check against a local http.server for thescapegallery.com.
Usage: python3 -m http.server 8911 & then python3 visual_check.py
"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8911"
PAGES = [
    "/",
    "/about/",
    "/gallery/",
    "/gallery/blue-mountains/",
    "/gallery/curated-balance/",
    "/gallery/elderfall-refuge/",
    "/gallery/ledgers-fall/",
    "/gallery/paludarium-45e/",
    "/gallery/pascals-pond/",
    "/stories/",
    "/styles/",
    "/404.html",
]

VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}


def main():
    issues = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for vp_name, vp in VIEWPORTS.items():
            context = browser.new_context(viewport=vp)
            page = context.new_page()
            console_errors = []
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            for path in PAGES:
                url = BASE + path
                errors_before = len(console_errors)
                try:
                    resp = page.goto(url, wait_until="load", timeout=15000)
                    status = resp.status if resp else None
                except Exception as e:
                    issues.append(f"{vp_name} {path}: navigation failed: {e}")
                    continue
                if status and status >= 400:
                    issues.append(f"{vp_name} {path}: HTTP {status}")
                # check horizontal overflow
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth + 2"
                )
                if overflow:
                    issues.append(f"{vp_name} {path}: horizontal overflow detected")
                new_errors = console_errors[errors_before:]
                real_errors = [
                    e for e in new_errors
                    if "cdn.shopify.com" not in e and "hakkai.com" not in e
                    and "net::ERR_" not in e
                    and "Failed to load resource" not in e
                ]
                if real_errors:
                    issues.append(f"{vp_name} {path}: console errors: {real_errors}")
            context.close()
        browser.close()

    print(f"Checked {len(PAGES)} pages x {len(VIEWPORTS)} viewports.")
    if issues:
        print(f"\n{len(issues)} ISSUES:")
        for i in issues:
            print(f"  [ISSUE] {i}")
        sys.exit(1)
    else:
        print("No layout overflow or real JS console errors found (CDN image failures expected/ignored).")
        sys.exit(0)


if __name__ == "__main__":
    main()
