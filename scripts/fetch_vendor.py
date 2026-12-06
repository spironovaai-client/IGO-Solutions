"""Download pinned front-end libraries, fonts and icons into app/static/vendor.

Everything the site needs at runtime is self-hosted (no third-party CDN calls from
visitors' browsers), which keeps the Content-Security-Policy strict and avoids
GDPR issues with remote font/script hosts.

Run:  python scripts/fetch_vendor.py           (download + write vendor.lock.json)
      python scripts/fetch_vendor.py --verify  (check files against the lock)
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "app" / "static" / "vendor"
ICON_DIR = ROOT / "app" / "static" / "icons"
LOCK = ROOT / "vendor.lock.json"
CDN = "https://cdn.jsdelivr.net/npm"

# (package, version, [(remote path, local path)], licence)
PACKAGES: list[tuple[str, str, list[tuple[str, str]], str]] = [
    ("bootstrap", "5.3.8", [
        ("dist/css/bootstrap.min.css", "bootstrap/bootstrap.min.css"),
        ("dist/js/bootstrap.bundle.min.js", "bootstrap/bootstrap.bundle.min.js"),
    ], "MIT"),
    ("gsap", "3.15.0", [
        ("dist/gsap.min.js", "gsap/gsap.min.js"),
        ("dist/ScrollTrigger.min.js", "gsap/ScrollTrigger.min.js"),
    ], "GSAP Standard 'No Charge' License"),
    ("lenis", "1.3.27", [
        ("dist/lenis.min.js", "lenis/lenis.min.js"),
        ("dist/lenis.css", "lenis/lenis.css"),
    ], "MIT"),
    ("lottie-web", "5.13.0", [
        ("build/player/lottie_light.min.js", "lottie/lottie_light.min.js"),
    ], "MIT"),
    # three ships unminified builds only; jsDelivr's minified copies are vendored and
    # hash-locked. three.module imports "./three.core.js", so the core keeps that name.
    ("three", "0.186.1", [
        ("build/three.module.min.js", "three/three.module.min.js"),
        ("build/three.core.min.js", "three/three.core.js"),
    ], "MIT"),
    ("@fontsource-variable/inter", "5.3.0", [
        ("files/inter-latin-wght-normal.woff2", "fonts/inter-latin-wght-normal.woff2"),
    ], "OFL-1.1"),
    ("@fontsource-variable/manrope", "5.3.0", [
        ("files/manrope-latin-wght-normal.woff2", "fonts/manrope-latin-wght-normal.woff2"),
    ], "OFL-1.1"),
]

BOOTSTRAP_ICONS_VERSION = "1.13.1"
# Only the icons the site uses are bundled into a single SVG sprite.
ICONS = sorted(set("""
arrow-right arrow-up-right arrow-left arrow-up arrow-down chevron-down chevron-right list x-lg
briefcase diagram-3 clipboard-check bar-chart-line code-slash
mortarboard ui-checks bezier2 graph-up-arrow gear-wide-connected speedometer2 stars broadcast-pin
envelope telephone geo-alt building globe2 shield-check award people person-badge
calendar-event clock file-earmark-pdf download newspaper megaphone check-circle-fill check2
exclamation-triangle exclamation-circle info-circle lightning-charge layers cpu water truck boxes
cash-coin journal-check hospital heart trophy patch-check house-door translate clock-history
chat-dots layout-split graph-up bullseye hdd-network recycle send search compass
diagram-2 file-earmark-text link-45deg box-arrow-up-right signpost-split hourglass-split
people-fill lightbulb rocket-takeoff database cloud-check play-circle sliders tools
plus-lg pencil-square trash3 arrow-counterclockwise eye box-arrow-right image lock-fill key
person-gear shield-lock calendar-x check-circle x-circle
""".split()))


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "igo-vendor-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (pinned https URLs)
        return resp.read()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_icon_sprite() -> dict:
    symbols, hashes, missing = [], {}, []
    for name in ICONS:
        url = f"{CDN}/bootstrap-icons@{BOOTSTRAP_ICONS_VERSION}/icons/{name}.svg"
        try:
            svg = fetch(url).decode("utf-8")
        except Exception:  # noqa: BLE001
            missing.append(name)
            continue
        hashes[name] = sha256(svg.encode())
        view_box = re.search(r'viewBox="([^"]+)"', svg).group(1)
        inner = re.sub(r"^.*?<svg[^>]*>|</svg>\s*$", "", svg, flags=re.S).strip()
        symbols.append(f'<symbol id="{name}" viewBox="{view_box}">{inner}</symbol>')
    if missing:
        print("  ! missing icons:", ", ".join(missing))
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    sprite = (
        '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">'
        f"<!-- Bootstrap Icons {BOOTSTRAP_ICONS_VERSION} (MIT) subset -->"
        + "".join(symbols)
        + "</svg>\n"
    )
    (ICON_DIR / "sprite.svg").write_text(sprite, encoding="utf-8")
    return {"version": BOOTSTRAP_ICONS_VERSION, "licence": "MIT", "icons": hashes,
            "sprite_sha256": sha256(sprite.encode())}


def main() -> int:
    if "--verify" in sys.argv:
        lock = json.loads(LOCK.read_text())
        bad = 0
        for entry in lock["files"]:
            data = (VENDOR / entry["path"]).read_bytes()
            if sha256(data) != entry["sha256"]:
                print("MISMATCH", entry["path"]); bad += 1
        print("ok" if not bad else f"{bad} mismatches")
        return 1 if bad else 0

    files = []
    for pkg, version, items, licence in PACKAGES:
        for remote, local in items:
            url = f"{CDN}/{pkg}@{version}/{remote}"
            print("fetch", url)
            data = fetch(url)
            dest = VENDOR / local
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            files.append({"package": pkg, "version": version, "licence": licence,
                          "source": url, "path": local, "bytes": len(data), "sha256": sha256(data)})
    print("building icon sprite …")
    icons = build_icon_sprite()
    LOCK.write_text(json.dumps({"files": files, "bootstrap_icons": icons}, indent=2) + "\n")
    print(f"wrote {len(files)} files + sprite ({len(icons['icons'])} icons) -> {LOCK.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
