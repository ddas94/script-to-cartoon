#!/usr/bin/env python3
"""Cut a picture sheet into sprites and render a story.json to a vertical MP4.

  studio.py cut SHEET.png OUT_DIR NAME [NAME ...]   one name per drawing, left to right, top to bottom
  studio.py check STORY.json OUT.png                contact sheet of every key moment
  studio.py render STORY.json OUT.mp4 [--scale 0.5] [--fps N]
"""
import argparse
import json
import math
import multiprocessing as mp
import random
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

INK = (24, 20, 20)
KEYS = {
    "story": {"size", "fps", "background", "lines", "layers", "camera", "shake", "puffs", "sounds", "tail"},
    "line": {"voice", "seconds", "gap", "text"},
    "layer": {"id", "poses", "rect", "color", "at", "height", "depth", "anchor", "move", "from", "to", "breathe"},
    "move": {"t", "x", "y", "scale", "rot", "ease", "arc"},
    "camera": {"t", "x", "y", "zoom", "ease"},
    "shake": {"t", "for", "px"},
    "puff": {"t", "for", "at", "depth", "color", "size"},
    "sound": {"t", "file", "db"},
}


class StoryError(Exception):
    pass


def check_keys(kind, item):
    extra = set(item) - KEYS[kind]
    if extra:
        raise StoryError(f"unknown {kind} key {sorted(extra)}; allowed: {sorted(KEYS[kind])}")


def bgr(text):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(text)):
        raise StoryError(f"colour must look like #RRGGBB, got {text!r}")
    return tuple(int(text[i:i + 2], 16) for i in (5, 3, 1))


# ---------------------------------------------------------------- cut

def key_flat_background(img):
    """Alpha for an opaque picture: remove the border colour, but only where it touches the border."""
    border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]).astype(np.float32)
    dist = np.linalg.norm(img.astype(np.float32) - np.median(border, axis=0), axis=2)
    _, labels = cv2.connectedComponents((dist < 45).astype(np.uint8), connectivity=4)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    solid = (~np.isin(labels, edge[edge > 0])).astype(np.uint8) * 255
    return cv2.GaussianBlur(cv2.erode(solid, np.ones((3, 3), np.uint8)), (3, 3), 0)


def cut(sheet, out_dir, names):
    img = cv2.imread(str(sheet), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise StoryError(f"cannot read picture {sheet}")
    if any(not re.fullmatch(r"[\w-]+", n) for n in names) or len(set(names)) != len(names):
        raise StoryError("names must be unique and use only letters, digits, _ and -")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 3 or img[..., 3].min() > 250:
        img = np.dstack([img[..., :3], key_flat_background(img[..., :3])])
    alpha = img[..., 3]
    # Join loose bits (a sweat drop, a held object) to the drawing they belong to.
    reach = max(3, min(alpha.shape) // 100)
    joined = cv2.dilate((alpha > 24).astype(np.uint8), np.ones((reach, reach), np.uint8))
    _, labels, stats, centres = cv2.connectedComponentsWithStats(joined)
    areas = stats[1:, cv2.CC_STAT_AREA]
    found = [i + 1 for i, a in enumerate(areas) if a > 0.02 * areas.max()] if len(areas) else []
    if len(found) != len(names):
        raise StoryError(f"found {len(found)} separate drawings but got {len(names)} names; "
                         "regenerate with more empty space between drawings, or fix the name list")
    row_h = np.median([stats[i, cv2.CC_STAT_HEIGHT] for i in found])
    rows = []
    for i in sorted(found, key=lambda i: centres[i][1]):
        if rows and centres[i][1] - centres[rows[-1][0]][1] < row_h / 2:
            rows[-1].append(i)
        else:
            rows.append([i])
    order = [i for row in rows for i in sorted(row, key=lambda i: centres[i][0])]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, i in zip(names, order):
        x, y, w, h = stats[i, :4]
        piece = img[y:y + h, x:x + w].copy()
        piece[labels[y:y + h, x:x + w] != i] = 0
        core = cv2.erode((piece[..., 3] > 24).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        see_through = float((piece[..., 3][core] < 230).mean()) if core.any() else 0
        note = f"  WARNING {see_through:.0%} see-through, regenerate on a flat background" if see_through > .02 else ""
        cv2.imwrite(str(out_dir / f"{name}.png"), piece)
        print(f"{name}: {w}x{h}{note}")


# ---------------------------------------------------------------- timing

def seconds_of(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout)
    except ValueError:
        raise StoryError(f"cannot read the length of {path}: {out.stderr.strip()}") from None


EASE = {
    "linear": lambda u: u,
    "smooth": lambda u: u * u * (3 - 2 * u),
    "in": lambda u: u * u * u,
    "out": lambda u: 1 - (1 - u) ** 3,
    "back": lambda u: 1 + 2.7 * (u - 1) ** 3 + 1.7 * (u - 1) ** 2,
    "cut": lambda u: float(u >= 1),
}


def track(keys, name, start, t):
    """Value of one animated property at time t. It holds still up to a key that does not mention it."""
    before, t0 = start, 0.0
    for k in keys:
        after = k.get(name, before)
        if t < k["t"]:
            u = (t - t0) / max(k["t"] - t0, 1e-6)
            return before + (after - before) * EASE[k.get("ease", "smooth")](u)
        before, t0 = after, k["t"]
    return before


class Story:
    def __init__(self, path, scale=1.0, fps=None):
        path = Path(path)
        self.dir = path.resolve().parent
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise StoryError(f"{path}: {e}") from None
        check_keys("story", d)
        self.S = scale
        self.w, self.h = d.get("size", [1080, 1920])
        self.W, self.H = (round(v * scale / 2) * 2 for v in (self.w, self.h))
        self.fps = fps or d.get("fps", 30)
        self.audio = []
        self.starts, self.ends = [], []
        t = 0.1
        if not d.get("lines"):
            raise StoryError("story needs at least one entry in lines")
        for line in d["lines"]:
            check_keys("line", line)
            if "voice" in line:
                f = self.file(line["voice"])
                length = seconds_of(f)
                self.audio.append((t, f, 0.0))
            elif "seconds" in line:
                length = line["seconds"]
            else:
                raise StoryError("each line needs voice (a file) or seconds (a silent placeholder)")
            self.starts.append(t)
            self.ends.append(t + length)
            t += length + line.get("gap", 0.2)
        self.length = self.ends[-1] + d.get("tail", 0.5)
        self.frames = round(self.length * self.fps)
        for s in d.get("sounds", []):
            check_keys("sound", s)
            self.audio.append((max(0, self.when(s["t"])), self.file(s["file"]), s.get("db", -18)))
        self.camera = self.keyed("camera", d.get("camera", []))
        self.shake = [dict(s, t=self.when(s["t"])) for s in d.get("shake", []) if not check_keys("shake", s)]
        self.background = self.paint_background(d.get("background", "#CFEAF2"))
        self.items = [self.layer(l) for l in d.get("layers", [])] + [self.puff(p) for p in d.get("puffs", [])]
        self.items.sort(key=lambda i: -i["depth"])  # stable: equal depth keeps file order

    def file(self, name):
        f = (self.dir / name).resolve()
        if not f.is_file():
            raise StoryError(f"file not found: {f}")
        return f

    def when(self, e):
        """Seconds, or a script position: "L2" (line 2 starts), "L2.end-0.1", "end"."""
        if isinstance(e, (int, float)):
            return float(e)
        m = re.fullmatch(r"(?:L(\d+)(\.end)?|(end))\s*([+-]\s*\d*\.?\d+)?", str(e))
        if not m or (m[1] and not 1 <= int(m[1]) <= len(self.starts)):
            raise StoryError(f"bad time {e!r}; use seconds, L1..L{len(self.starts)}, L1.end or end, plus an offset")
        base = self.length if m[3] else (self.ends if m[2] else self.starts)[int(m[1]) - 1]
        return base + float((m[4] or "0").replace(" ", ""))

    def keyed(self, kind, keys):
        out = []
        for k in keys:
            check_keys(kind, k)
            if k.get("ease", "smooth") not in EASE:
                raise StoryError(f"unknown ease {k['ease']!r}; use {sorted(EASE)}")
            out.append(dict(k, t=self.when(k["t"])))
        if out != sorted(out, key=lambda k: k["t"]):
            raise StoryError(f"{kind} keys must be in time order: {[k['t'] for k in keys]}")
        return out

    def paint_background(self, spec):
        """One colour, or [top, bottom] for a gradient."""
        top, bottom = (bgr(c) for c in (spec if isinstance(spec, list) else [spec, spec]))
        u = np.linspace(0, 1, self.H, dtype=np.float32)[:, None, None]
        column = np.float32(top) * (1 - u) + np.float32(bottom) * u
        return np.repeat(np.rint(column).astype(np.uint8), self.W, axis=1)

    def layer(self, l):
        check_keys("layer", l)
        if ("poses" in l) == ("rect" in l):
            raise StoryError(f"layer {l.get('id')} needs either poses or rect")
        out = {"kind": "rect", "depth": l.get("depth", 1), "move": self.keyed("move", l.get("move", [])),
               "from": self.when(l.get("from", 0)), "to": self.when(l.get("to", "end")) + 1e-3}
        if out["depth"] <= 0:
            raise StoryError("depth must be above 0 (1 = the main character, bigger = further away)")
        if "rect" in l:
            x, y, w, h = l["rect"]
            return dict(out, at=(x, y), size=(w, h), color=bgr(l.get("color", "#8CC084")))
        poses = l["poses"] if isinstance(l["poses"], list) else [[0, l["poses"]]]
        zoom = max([1] + [k.get("zoom", 1) for k in self.camera])
        biggest = max([1] + [k.get("scale", 1) for k in out["move"]])
        need = self.S * biggest * self.zoom_at(zoom, out["depth"])
        out.update(kind="sprite", at=l.get("at", [self.w / 2, self.h * .8]), anchor=l.get("anchor", "feet"), poses=[])
        if out["anchor"] not in ("feet", "center"):
            raise StoryError("anchor must be feet or center")
        out["breathe"] = l.get("breathe", out["anchor"] == "feet" and len(poses) > 1)
        unit = None
        for t, name, *height in poses:
            img = cv2.imread(str(self.file(name)), cv2.IMREAD_UNCHANGED)
            if img is None or img.ndim != 3 or img.shape[2] != 4:
                raise StoryError(f"{name} must be a PNG with a transparent background (run cut on it)")
            # All poses share the first pose's scale, so a character keeps its size when it changes pose.
            unit = unit or l.get("height", 800) / img.shape[0]
            k = height[0] / img.shape[0] if height else unit
            foot = img[int(img.shape[0] * .8):, :, 3].astype(np.float64).sum(axis=0)
            ax = float((foot * np.arange(len(foot))).sum() / max(foot.sum(), 1))
            ay = float(img.shape[0])
            if out["anchor"] == "center":
                ax, ay = img.shape[1] / 2, img.shape[0] / 2
            pm = img.astype(np.float32)
            pm[..., :3] *= pm[..., 3:] / 255
            shrink = min(1.0, k * need)
            if shrink < 1:
                pm = cv2.resize(pm, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
            # A clear border lets the edge blend smoothly when the sprite is rotated.
            pm = cv2.copyMakeBorder(pm, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
            out["poses"].append((self.when(t), np.rint(pm).astype(np.uint8), k / shrink,
                                 ax * shrink + 2, ay * shrink + 2))
        if [p[0] for p in out["poses"]] != sorted(p[0] for p in out["poses"]):
            raise StoryError(f"poses of {l.get('id')} must be in time order")
        return out

    def puff(self, p):
        check_keys("puff", p)
        return {"kind": "puff", "depth": p.get("depth", 1), "t": self.when(p["t"]), "for": p.get("for", 1),
                "at": p["at"], "size": p.get("size", 60), "color": bgr(p.get("color", "#F4F1EA"))}

    # ------------------------------------------------------------ drawing

    @staticmethod
    def zoom_at(zoom, depth):
        return 1 + (zoom - 1) / depth

    def project(self, x, y, depth, cam):
        """Story px to screen px. With the camera at rest, what you place is where it appears."""
        cx, cy, zoom = cam
        z = self.zoom_at(zoom, depth)
        return (self.S * (self.w / 2 + (x - self.w / 2) * z - (cx - self.w / 2) * zoom / depth),
                self.S * (self.h / 2 + (y - self.h / 2) * z - (cy - self.h / 2) * zoom / depth), self.S * z)

    def frame(self, t):
        cam = [track(self.camera, "x", self.w / 2, t), track(self.camera, "y", self.h / 2, t),
               track(self.camera, "zoom", 1, t)]
        for s in self.shake:
            u = (t - s["t"]) / s.get("for", .5)
            if 0 <= u < 1:
                a = s.get("px", 14) * (1 - u) ** 2
                cam[0] += a * math.sin(t * 71)
                cam[1] += a * math.sin(t * 53 + 1)
        out = self.background.copy()
        for item in self.items:
            getattr(self, "draw_" + item["kind"])(out, item, t, cam)
        return out

    def placed(self, item, t):
        x, y = (track(item["move"], n, item["at"][i], t) for i, n in enumerate("xy"))
        t0 = 0.0
        for k in item["move"]:
            if "arc" in k and t0 < t < k["t"]:
                u = (t - t0) / (k["t"] - t0)
                y -= k["arc"] * 4 * u * (1 - u)
            t0 = k["t"]
        return x, y, track(item["move"], "scale", 1, t)

    def draw_rect(self, out, item, t, cam):
        if not item["from"] <= t <= item["to"]:
            return
        x, y, grow = self.placed(item, t)
        x0, y0, _ = self.project(x, y, item["depth"], cam)
        x1, y1, _ = self.project(x + item["size"][0] * grow, y + item["size"][1] * grow, item["depth"], cam)
        x0, x1 = (int(np.clip(round(v), 0, self.W)) for v in (x0, x1))
        y0, y1 = (int(np.clip(round(v), 0, self.H)) for v in (y0, y1))
        out[y0:y1, x0:x1] = item["color"]

    def draw_sprite(self, out, item, t, cam):
        if not item["from"] <= t <= item["to"]:
            return
        pose = item["poses"][0]
        dip = 0.0
        for i, p in enumerate(item["poses"]):
            if p[0] <= t:
                pose = p
            if i:  # squash through the swap, so the change of drawing reads as a movement
                dip = max(dip, 1 - abs(t - p[0]) / .1)
        _, img, k, ax, ay = pose
        x, y, grow = self.placed(item, t)
        px, py, z = self.project(x, y, item["depth"], cam)
        sx = sy = k * grow * z
        sx *= 1 + .06 * dip
        sy *= 1 - .09 * dip
        if item["breathe"]:
            sy *= 1 + .008 * math.sin(t * 3.6)
        if sx < 1e-3:
            return
        r = math.radians(track(item["move"], "rot", 0, t))
        m = np.array([[math.cos(r) * sx, -math.sin(r) * sy], [math.sin(r) * sx, math.cos(r) * sy]])
        shift = np.array([px, py]) - m @ [ax, ay]
        h, w = img.shape[:2]
        corners = np.array([[0, 0], [w, 0], [0, h], [w, h]]) @ m.T + shift
        x0, y0 = np.maximum(np.floor(corners.min(0)), 0).astype(int)
        x1, y1 = np.minimum(np.ceil(corners.max(0)), [self.W, self.H]).astype(int)
        if x1 <= x0 or y1 <= y0:
            return
        warp = np.column_stack([m, shift - [x0, y0]])
        piece = cv2.warpAffine(img, warp, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_LINEAR)
        roi = out[y0:y1, x0:x1]
        keep = cv2.cvtColor(255 - piece[..., 3], cv2.COLOR_GRAY2BGR)
        roi[:] = cv2.add(cv2.multiply(roi, keep, scale=1 / 255), piece[..., :3])

    def draw_puff(self, out, item, t, cam):
        circles = []
        for i in range(int(item["for"] / .09) + 1):
            u = (t - item["t"] - i * .09) / 1.1
            if not 0 < u < 1:
                continue
            rnd = random.Random(i)
            size = item["size"]
            x = item["at"][0] + size * (rnd.uniform(-.5, .5) + rnd.uniform(-1.2, 1.2) * u)
            y = item["at"][1] - size * 4 * u
            px, py, z = self.project(x, y, item["depth"], cam)
            circles.append((round(px), round(py), size * z * rnd.uniform(.6, 1) * math.sin(math.pi * u)))
            line = max(2, 7 * z)
        # Ink first, then fill, gives the whole cloud one outline.
        for grow, color in ((1, INK), (0, item["color"])):
            for px, py, r in circles:
                if r < line:  # smaller than its own outline: would show as a black dot
                    continue
                cv2.circle(out, (px, py), round(r + grow * line), color, -1, cv2.LINE_AA)


# ---------------------------------------------------------------- output

_story = None


def _open(*args):
    global _story
    cv2.setNumThreads(1)
    _story = Story(*args)


def _frame(i):
    return _story.frame(i / _story.fps).tobytes()


def render(path, out, scale=1.0, fps=None):
    s = Story(path, scale, fps)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{s.W}x{s.H}",
           "-r", str(s.fps), "-i", "-"]
    for _, f, _ in s.audio:
        cmd += ["-i", str(f)]
    if s.audio:
        parts = [f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={db}dB,adelay={round(t * 1000)}:all=1[a{i}]"
                 for i, (t, _, db) in enumerate(s.audio, 1)]
        mix = "".join(f"[a{i}]" for i in range(1, len(s.audio) + 1))
        parts.append(f"{mix}amix=inputs={len(s.audio)}:normalize=0,alimiter=limit=0.89:level=0,apad[a]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-t", f"{s.frames / s.fps:.4f}", str(out)]
    # spawn, not fork: OpenCV has threads running, and forking those can hang.
    with mp.get_context("spawn").Pool(initializer=_open, initargs=(path, scale, fps)) as pool:
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for data in pool.imap(_frame, range(s.frames), chunksize=4):
                ff.stdin.write(data)
            ff.stdin.close()
        except BrokenPipeError:
            pass  # ffmpeg stopped early; its own message is on screen and the exit code is checked below
    if ff.wait():
        raise StoryError("ffmpeg failed, see its message above")
    print(f"{out}: {s.W}x{s.H}, {s.fps} fps, {s.length:.1f} s")


def check(path, out):
    s = Story(path, .25)
    times = {0.0, s.length - .05, *(t + .02 for t in s.starts), *((a + b) / 2 for a, b in zip(s.starts, s.ends))}
    for item in s.items:
        times |= {p[0] + .12 for p in item.get("poses", [])} | {k["t"] for k in item.get("move", [])}
        if item["kind"] == "puff":
            times.add(item["t"] + .5)
    # Moments closer than 0.1 s look the same.
    picked = []
    for t in sorted(t for t in times if 0 <= t < s.length):
        if not picked or t - picked[-1] >= .1:
            picked.append(t)
    tiles = []
    for t in picked:
        f = s.frame(t)
        cv2.putText(f, f"{t:.2f}s", (8, 24), 0, .7, (255, 255, 255), 4, cv2.LINE_AA)
        cv2.putText(f, f"{t:.2f}s", (8, 24), 0, .7, (0, 0, 0), 1, cv2.LINE_AA)
        tiles.append(cv2.copyMakeBorder(f, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=(255, 255, 255)))
    cols = min(6, len(tiles))
    tiles += [np.full_like(tiles[0], 255)] * (-len(tiles) % cols)
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]))
    print(f"{out}: {len(picked)} moments")
    for n, (a, b) in enumerate(zip(s.starts, s.ends), 1):
        print(f"L{n}: {a:.2f} to {b:.2f} s")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cut")
    c.add_argument("sheet"), c.add_argument("out_dir"), c.add_argument("names", nargs="+")
    k = sub.add_parser("check")
    k.add_argument("story"), k.add_argument("out")
    r = sub.add_parser("render")
    r.add_argument("story"), r.add_argument("out")
    r.add_argument("--scale", type=float, default=1.0), r.add_argument("--fps", type=int)
    a = p.parse_args()
    try:
        if a.cmd == "cut":
            cut(a.sheet, a.out_dir, a.names)
        elif a.cmd == "check":
            check(a.story, a.out)
        else:
            render(a.story, a.out, a.scale, a.fps)
    except StoryError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
