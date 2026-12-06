"""Render the default Open Graph image (1200x630) from HTML with Playwright.

Run: python scripts/generate_og_image.py
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
OUT = STATIC / "images" / "branding" / "og-default.jpg"

HTML = f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: Manrope; src: url('{(STATIC / "vendor/fonts/manrope-latin-wght-normal.woff2").as_uri()}'); font-weight: 200 800; }}
@font-face {{ font-family: Inter; src: url('{(STATIC / "vendor/fonts/inter-latin-wght-normal.woff2").as_uri()}'); font-weight: 100 900; }}
html, body {{ margin: 0; width: 1200px; height: 630px; overflow: hidden; }}
body {{ background: radial-gradient(ellipse 60% 80% at 85% 20%, rgba(24,160,240,.35), transparent 60%),
        linear-gradient(135deg, #071731, #0A1F3F 45%, #12336E); color: #fff; font-family: Inter; position: relative; }}
.grid {{ position: absolute; inset: 0; background-image: linear-gradient(rgba(159,201,232,.07) 1px, transparent 1px),
        linear-gradient(90deg, rgba(159,201,232,.07) 1px, transparent 1px); background-size: 60px 60px; }}
.arc1 {{ position: absolute; right: -160px; bottom: -260px; width: 760px; height: 760px; border-radius: 50%;
        border: 26px solid rgba(2,119,196,.45); }}
.arc2 {{ position: absolute; right: -60px; bottom: -330px; width: 640px; height: 640px; border-radius: 50%;
        border: 14px solid rgba(247,130,12,.75); }}
.wrap {{ position: absolute; inset: 0; padding: 80px 90px; display: flex; flex-direction: column; justify-content: space-between; }}
.brand {{ display: flex; align-items: center; gap: 22px; }}
.brand img {{ width: 104px; height: 104px; filter: drop-shadow(0 10px 24px rgba(0,0,0,.35)); }}
.name {{ font-family: Manrope; font-weight: 800; font-size: 46px; letter-spacing: .02em; line-height: 1; }}
.sub {{ font-family: Manrope; font-weight: 600; font-size: 20px; letter-spacing: .2em; color: #9FC9E8; margin-top: 6px; }}
h1 {{ font-family: Manrope; font-weight: 800; font-size: 64px; line-height: 1.06; letter-spacing: -.03em; margin: 0; max-width: 840px; }}
h1 span {{ background: linear-gradient(100deg, #FDB840, #F7820C); -webkit-background-clip: text; color: transparent; }}
.bar {{ width: 120px; height: 6px; border-radius: 6px; background: linear-gradient(90deg, #FDA50F, #F7820C); margin-top: 28px; }}
.foot {{ font-size: 24px; color: #C5D3E6; }}
</style></head><body><div class="grid"></div><div class="arc1"></div><div class="arc2"></div>
<div class="wrap">
  <div class="brand"><img src="{(STATIC / "images/branding/igo-emblem-512.png").as_uri()}" alt="">
    <div><div class="name">IGO</div><div class="sub">SOLUTIONS</div></div></div>
  <div><h1>Technology for <span>ports, shipping and logistics</span></h1><div class="bar"></div></div>
  <div class="foot">Consulting · Software · Terminal automation · igosolutions.eu</div>
</div></body></html>"""


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630})
        # Navigate to a file:// page so local fonts and images may load (set_content cannot).
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as fh:
            fh.write(HTML)
        page.goto(Path(fh.name).as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)
        Path(fh.name).unlink(missing_ok=True)
        page.screenshot(path=str(OUT), type="jpeg", quality=86)
        browser.close()
    print("wrote", OUT)


if __name__ == "__main__":
    main()
