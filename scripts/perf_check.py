"""Lab performance check with Playwright (Chromium): LCP, CLS, FCP, transfer size.

Approximates a mid-range mobile device: 4x CPU slowdown + "fast 4G" network.
This is not Lighthouse; use it for regressions and run Lighthouse/PageSpeed Insights
against the deployed site for official scores.

Run: python scripts/perf_check.py --base http://127.0.0.1:8001 --paths / /about /contact
"""

from __future__ import annotations

import argparse
import json

from playwright.sync_api import sync_playwright

OBSERVE = """
window.__perf = { lcp: 0, cls: 0 };
new PerformanceObserver(l => { for (const e of l.getEntries()) window.__perf.lcp = e.startTime; })
  .observe({ type: 'largest-contentful-paint', buffered: true });
new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__perf.cls += e.value; })
  .observe({ type: 'layout-shift', buffered: true });
"""

PROFILES = {
    "mobile": {"viewport": {"width": 412, "height": 823}, "cpu": 4,
               "net": {"offline": False, "latency": 150, "downloadThroughput": 1.6 * 1024 * 1024 / 8,
                       "uploadThroughput": 750 * 1024 / 8}},
    "desktop": {"viewport": {"width": 1440, "height": 900}, "cpu": 1,
                "net": {"offline": False, "latency": 40, "downloadThroughput": 10 * 1024 * 1024 / 8,
                        "uploadThroughput": 5 * 1024 * 1024 / 8}},
}


def measure(browser, url: str, profile: str) -> dict:
    cfg = PROFILES[profile]
    ctx = browser.new_context(viewport=cfg["viewport"])
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", cfg["net"])
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": cfg["cpu"]})
    page.add_init_script(OBSERVE)
    page.goto(url, wait_until="load")
    page.wait_for_timeout(3500)
    data = page.evaluate("""() => {
        const nav = performance.getEntriesByType('navigation')[0];
        const fcp = performance.getEntriesByName('first-contentful-paint')[0];
        const res = performance.getEntriesByType('resource');
        const bytes = res.reduce((s, r) => s + (r.transferSize || 0), nav.transferSize || 0);
        return { lcp_ms: Math.round(window.__perf.lcp), cls: +window.__perf.cls.toFixed(3),
                 fcp_ms: Math.round(fcp ? fcp.startTime : 0), ttfb_ms: Math.round(nav.responseStart),
                 requests: res.length + 1, transfer_kb: Math.round(bytes / 1024),
                 html_kb: Math.round((nav.transferSize || 0) / 1024) };
    }""")
    ctx.close()
    return {"url": url, "profile": profile, **data}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8001")
    ap.add_argument("--paths", nargs="+", default=["/"])
    ap.add_argument("--profiles", nargs="+", default=["mobile", "desktop"])
    args = ap.parse_args()
    out = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for path in args.paths:
            for profile in args.profiles:
                out.append(measure(browser, args.base + path, profile))
        browser.close()
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
