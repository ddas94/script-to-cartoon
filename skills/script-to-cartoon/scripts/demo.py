#!/usr/bin/env python3
"""Free demo: draws its own picture sheet (no AI, no account), then cuts and renders it.

  demo.py OUT_DIR [--scale 0.5]

The toaster is an original drawing, covered by this project's MIT licence.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

STUDIO = Path(__file__).with_name("studio.py")
INK, BODY, SHADE, WHITE = (24, 20, 20, 255), (77, 148, 240, 255), (60, 120, 205, 255), (255, 255, 255, 255)


def shape(img, points, fill, width=14):
    pts = np.int32(points)
    cv2.fillPoly(img, [pts], fill, cv2.LINE_AA)
    cv2.polylines(img, [pts], True, INK, width, cv2.LINE_AA)


def limb(img, points):
    cv2.polylines(img, [np.int32(points)], False, INK, 20, cv2.LINE_AA)
    cv2.circle(img, points[-1], 20, INK, -1, cv2.LINE_AA)


def toaster(img, x, y, mood):
    limb(img, [(x - 80, y + 150), (x - 80, y + 270), (x - 115, y + 280)])
    limb(img, [(x + 80, y + 150), (x + 80, y + 270), (x + 115, y + 280)])
    arms = {"calm": (90, 60), "point": (60, -150), "shock": (-150, -150)}[mood]
    limb(img, [(x - 190, y), (x - 270, y + arms[0])])
    limb(img, [(x + 190, y), (x + 270, y + arms[1])])
    shape(img, [(x - 170, y - 150), (x + 170, y - 150), (x + 200, y + 160), (x - 200, y + 160)], BODY)
    cv2.rectangle(img, (x - 185, y + 105), (x + 185, y + 140), SHADE, -1)
    cv2.line(img, (x - 100, y - 150), (x + 100, y - 150), INK, 34, cv2.LINE_AA)
    big = 44 if mood == "shock" else 32
    for side in (-1, 1):
        cv2.circle(img, (x + side * 70, y - 45), big + 7, INK, -1, cv2.LINE_AA)
        cv2.circle(img, (x + side * 70, y - 45), big, WHITE, -1, cv2.LINE_AA)
        cv2.circle(img, (x + side * 70 + (12 if mood == "point" else 0), y - 45), 13, INK, -1, cv2.LINE_AA)
    if mood == "shock":
        cv2.ellipse(img, (x, y + 50), (28, 38), 0, 0, 360, INK, -1, cv2.LINE_AA)
    else:
        cv2.ellipse(img, (x, y + 25), (50, 30), 0, 10, 170, INK, 12, cv2.LINE_AA)


def bread(img, x, y):
    cv2.ellipse(img, (x, y - 50), (110, 70), 0, 0, 360, INK, -1, cv2.LINE_AA)
    shape(img, [(x - 88, y - 40), (x + 88, y - 40), (x + 88, y + 110), (x - 88, y + 110)], (120, 190, 235, 255))
    cv2.ellipse(img, (x, y - 50), (96, 56), 0, 0, 360, (120, 190, 235, 255), -1, cv2.LINE_AA)
    cv2.rectangle(img, (x - 60, y - 45), (x + 60, y + 80), (165, 222, 250, 255), -1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out"), p.add_argument("--scale", default="0.5")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sheet = np.zeros((1500, 1700, 4), np.uint8)
    toaster(sheet, 400, 370, "calm")
    toaster(sheet, 1250, 370, "point")
    toaster(sheet, 400, 1120, "shock")
    bread(sheet, 1250, 1120)
    cv2.imwrite(str(out / "sheet.png"), sheet)
    story = {
        "background": ["#8FD3E8", "#E9F7F2"],
        "lines": [{"text": "So this is my toast.", "seconds": 1.6},
                  {"text": "It goes up...", "seconds": 1.2},
                  {"text": "and it does not come back.", "seconds": 1.6}],
        "layers": [
            {"id": "hill", "rect": [-600, 1250, 2280, 1400], "color": "#A9D8A0", "depth": 3},
            {"id": "ground", "rect": [-600, 1500, 2280, 1200], "color": "#7DBE7A"},
            {"id": "bread", "poses": "art/bread.png", "anchor": "center", "height": 260, "at": [540, 1060],
             "move": [{"t": "L2", "y": 1060}, {"t": "L2+0.9", "y": -300, "rot": 400, "ease": "out"}]},
            {"id": "toaster", "height": 760, "at": [540, 1620],
             "poses": [[0, "art/calm.png"], ["L2", "art/shock.png"], ["L3", "art/point.png"]]},
        ],
        "camera": [{"t": "L2-0.1", "zoom": 1.12, "y": 1080}, {"t": "L2+0.9", "zoom": 1, "y": 960}],
        "shake": [{"t": "L2", "px": 18}],
        "puffs": [{"t": "L2", "for": 0.6, "at": [540, 880], "size": 70}],
    }
    (out / "story.json").write_text(json.dumps(story, indent=2))
    run = lambda *args: subprocess.run([sys.executable, str(STUDIO), *map(str, args)], check=True)
    run("cut", out / "sheet.png", out / "art", "calm", "point", "shock", "bread")
    run("check", out / "story.json", out / "check.png")
    run("render", out / "story.json", out / "demo.mp4", "--scale", a.scale)


if __name__ == "__main__":
    main()
