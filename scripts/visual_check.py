"""Visual QA: full-page screenshots at several widths + console-error and overflow report.

Usage:
  python scripts/visual_check.py --base http://127.0.0.1:8000 --out var/screenshots \
      --paths / /about /contact --widths 375 768 1024 1440
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright


def slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-") or "home"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default="var/screenshots")
    ap.add_argument("--paths", nargs="+", default=["/"])
    ap.add_argument("--widths", nargs="+", type=int, default=[375, 1440])
    ap.add_argument("--reduced-motion", action="store_true")
    ap.add_argument("--viewport-only", action="store_true", help="screenshot the first screen only")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in args.widths:
            ctx = browser.new_context(
                viewport={"width": width, "height": 900 if width >= 1024 else 812},
                device_scale_factor=1,
                reduced_motion="reduce" if args.reduced_motion else "no-preference",
            )
            for path in args.paths:
                page = ctx.new_page()  # fresh page per URL so listeners don't leak between paths
                errors: list[str] = []
                page.on("console", lambda m, e=errors: e.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda exc, e=errors: e.append(str(exc)))
                resp = page.goto(args.base + path, wait_until="networkidle")
                if resp and resp.status == 404:  # the expected 404 document logs a console error
                    errors[:] = [e for e in errors if "status of 404" not in e]
                page.wait_for_timeout(2600)
                if not args.viewport_only:
                    height = page.evaluate("document.documentElement.scrollHeight")
                    y = 0
                    while y < height:
                        page.mouse.wheel(0, 700)
                        page.wait_for_timeout(180)
                        y += 700
                    page.wait_for_timeout(1200)
                    page.evaluate("window.igoLenis ? igoLenis.scrollTo(0, {immediate: true}) : window.scrollTo(0, 0)")
                    page.wait_for_timeout(700)
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                file = out / f"{slug(path)}-{width}.png"
                page.screenshot(path=str(file), full_page=not args.viewport_only)
                report.append({"path": path, "width": width, "status": resp.status if resp else None,
                               "horizontal_overflow_px": overflow, "console_errors": errors,
                               "screenshot": str(file)})
                page.close()
            ctx.close()
        browser.close()
    print(json.dumps(report, indent=2))
    return 1 if any(r["console_errors"] or r["horizontal_overflow_px"] > 0 for r in report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
