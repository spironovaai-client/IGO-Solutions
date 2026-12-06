"""Generate the site's original Lottie animations (brand colours, no third-party assets).

Outputs app/static/animations/success-check.json and loading-dots.json.
Run: python scripts/build_lottie.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "animations"

BLUE = [0.008, 0.467, 0.769, 1]      # #0277C4
ORANGE = [0.969, 0.510, 0.047, 1]    # #F7820C
GOLD = [0.992, 0.647, 0.059, 1]      # #FDA50F
SKY_100 = [0.902, 0.945, 0.984, 1]   # #E6F1FB
NAVY = [0.071, 0.2, 0.431, 1]        # #12336E

EASE_OUT = {"i": {"x": [0.2], "y": [1]}, "o": {"x": [0.4], "y": [0]}}
EASE_OUT_2D = {"i": {"x": [0.2, 0.2], "y": [1, 1]}, "o": {"x": [0.4, 0.4], "y": [0, 0]}}
EASE_IO_2D = {"i": {"x": [0.45, 0.45], "y": [1, 1]}, "o": {"x": [0.55, 0.55], "y": [0, 0]}}


def static(v):
    return {"a": 0, "k": v}


def keyframes(frames, ease):
    """frames: [(t, value), ...] -> animated property."""
    out = []
    for i, (t, v) in enumerate(frames):
        kf = {"t": t, "s": v if isinstance(v, list) else [v]}
        if i < len(frames) - 1:
            kf.update(ease)
        out.append(kf)
    return {"a": 1, "k": out}


def transform(p=(0, 0), a=(0, 0), s=None):
    return {"ty": "tr", "p": static(list(p)), "a": static(list(a)),
            "s": s or static([100, 100]), "r": static(0), "o": static(100),
            "sk": static(0), "sa": static(0)}


def layer(ind, name, shapes, op):
    return {
        "ddd": 0, "ind": ind, "ty": 4, "nm": name, "sr": 1,
        "ks": {"o": static(100), "r": static(0), "p": static([0, 0, 0]),
               "a": static([0, 0, 0]), "s": static([100, 100, 100])},
        "ao": 0, "shapes": shapes, "ip": 0, "op": op, "st": 0, "bm": 0,
    }


def success_check() -> dict:
    op = 90
    disc = layer(3, "disc", [{
        "ty": "gr", "nm": "disc",
        "it": [
            {"ty": "el", "nm": "e", "p": static([60, 60]), "s": static([96, 96]), "d": 1},
            {"ty": "fl", "nm": "f", "c": static(SKY_100), "o": static(100), "r": 1},
            transform(p=(60, 60), a=(60, 60), s=keyframes([(0, [0, 0]), (22, [100, 100])], EASE_OUT_2D)),
        ],
    }], op)
    ring = layer(2, "ring", [{
        "ty": "gr", "nm": "ring",
        "it": [
            {"ty": "el", "nm": "e", "p": static([60, 60]), "s": static([96, 96]), "d": 1},
            {"ty": "tm", "nm": "trim", "s": static(0), "e": keyframes([(4, 0), (30, 100)], EASE_OUT),
             "o": static(0), "m": 1},
            {"ty": "st", "nm": "s", "c": static(BLUE), "o": static(100), "w": static(6), "lc": 2, "lj": 2},
            transform(),
        ],
    }], op)
    check = layer(1, "check", [{
        "ty": "gr", "nm": "check",
        "it": [
            {"ty": "sh", "nm": "p", "ks": static({"i": [[0, 0]] * 3, "o": [[0, 0]] * 3,
                                                  "v": [[40, 62], [54, 76], [82, 46]], "c": False})},
            {"ty": "tm", "nm": "trim", "s": static(0), "e": keyframes([(22, 0), (44, 100)], EASE_OUT),
             "o": static(0), "m": 1},
            {"ty": "st", "nm": "s", "c": static(ORANGE), "o": static(100), "w": static(7), "lc": 2, "lj": 2},
            transform(),
        ],
    }], op)
    return {"v": "5.7.4", "fr": 60, "ip": 0, "op": op, "w": 120, "h": 120, "nm": "IGO success",
            "ddd": 0, "assets": [], "layers": [check, ring, disc]}


def loading_dots() -> dict:
    op = 60
    layers = []
    for i, (x, colour) in enumerate([(14, NAVY), (32, BLUE), (50, ORANGE)]):
        d = i * 8
        frames = [(0, [x, 12]), (d, [x, 12]), (d + 14, [x, 5]), (d + 28, [x, 12]), (op, [x, 12])]
        frames = [f for j, f in enumerate(frames) if j == 0 or f[0] > frames[j - 1][0]]
        layers.append(layer(i + 1, f"dot{i + 1}", [{
            "ty": "gr", "nm": "dot",
            "it": [
                {"ty": "el", "nm": "e", "p": static([0, 0]), "s": static([9, 9]), "d": 1},
                {"ty": "fl", "nm": "f", "c": static(colour), "o": static(100), "r": 1},
                {**transform(), "p": keyframes(frames, EASE_IO_2D)},
            ],
        }], op))
    return {"v": "5.7.4", "fr": 60, "ip": 0, "op": op, "w": 64, "h": 20, "nm": "IGO loading",
            "ddd": 0, "assets": [], "layers": layers}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (("success-check.json", success_check()), ("loading-dots.json", loading_dots())):
        (OUT / name).write_text(json.dumps(data, separators=(",", ":")) + "\n")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
