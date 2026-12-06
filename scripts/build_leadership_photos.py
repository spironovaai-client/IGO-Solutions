"""Build the bundled leadership portraits from the original photos.

Originals live in content/leadership/originals/ (not served, not deployed). This script
crops each one to a consistent 4:5 head-and-shoulders frame, strips all metadata by
re-encoding, and writes two WebP sizes to app/static/images/leadership/:

    <slug>.webp      up to 960 px wide (profile pages, retina cards)
    <slug>-480.webp  480 px wide (cards)

Run after adding or replacing an original:  python scripts/build_leadership_photos.py
Photos uploaded later through the admin dashboard don't need this script.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "content" / "leadership" / "originals"
OUT = ROOT / "app" / "static" / "images" / "leadership"
RATIO = 4 / 5
SIZES = {"": 960, "-480": 480}

# slug -> (original file, crop box as fractions of the image: left, top, right, bottom or None for "auto")
PHOTOS: dict[str, tuple[str, tuple[float, float, float, float] | None]] = {
    "rajan-rengarajan": ("Rajan.jpg", None),
    "jay-pandya": ("Jay.jpg", None),
    "suresh-kumar": ("Suresh.jpg", None),
    "venkadesh-subbiah": ("Venkadesh.jpg", (0.007, 0.0, 0.934, 1.0)),
    "sugith": ("Sugith.jpg", None),
    "viswanathan-gopalan": ("Viswanathan Gopalan.png", None),
    "vinitha-mohanakrishnan": ("Vinitha.jpg", (0.185, 0.04, 0.735, 0.498)),
}


def frame(im: Image.Image, box: tuple[float, float, float, float] | None) -> Image.Image:
    w, h = im.size
    if box is None:
        # Keep the full width and the top of the photo (heads sit near the top edge).
        new_h = min(h, round(w / RATIO))
        new_w = round(new_h * RATIO)
        left = (w - new_w) // 2
        return im.crop((left, 0, left + new_w, new_h))
    left, top, right, bottom = (round(v * s) for v, s in zip(box, (w, h, w, h)))
    crop = im.crop((left, top, right, bottom))
    cw, ch = crop.size
    # Snap to exactly 4:5 by trimming the bottom or the sides.
    if cw / ch > RATIO:
        new_w = round(ch * RATIO)
        off = (cw - new_w) // 2
        crop = crop.crop((off, 0, off + new_w, ch))
    else:
        crop = crop.crop((0, 0, cw, round(cw / RATIO)))
    return crop


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for slug, (file_name, box) in PHOTOS.items():
        path = SRC / file_name
        if not path.exists():
            print(f"missing original: {path}", file=sys.stderr)
            return 1
        with Image.open(path) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
        framed = frame(im, box)
        for suffix, width in SIZES.items():
            target_w = min(width, framed.width)
            target_h = round(target_w / RATIO)
            out = framed.resize((target_w, target_h), Image.Resampling.LANCZOS)
            dest = OUT / f"{slug}{suffix}.webp"
            out.save(dest, "WEBP", quality=82, method=6)
            print(f"{dest.relative_to(ROOT)}  {out.width}x{out.height}  {dest.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
