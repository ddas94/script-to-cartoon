"""Run: python3 -m unittest discover tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/script-to-cartoon/scripts"
sys.path.insert(0, str(SCRIPTS))
import studio  # noqa: E402


def probe(path, entries):
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True, check=True).stdout


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def story(self, **parts):
        f = self.dir / "story.json"
        f.write_text(json.dumps({"lines": [{"seconds": 1}, {"seconds": 1}], **parts}))
        return f

    def test_demo_renders(self):
        subprocess.run([sys.executable, str(SCRIPTS / "demo.py"), str(self.dir), "--scale", "0.25"], check=True)
        self.assertIn("270,480", probe(self.dir / "demo.mp4", "stream=width,height"))
        self.assertAlmostEqual(float(probe(self.dir / "demo.mp4", "format=duration")), 5.4, delta=.1)

    def test_cut_opaque_sheet_in_reading_order(self):
        sheet = np.full((600, 900, 3), (253, 207, 155), np.uint8)
        # Slightly different heights in the top row must not change the order. The hole keeps the paper colour.
        cv2.circle(sheet, (200, 170), 90, (0, 0, 255), -1)
        cv2.circle(sheet, (200, 170), 30, (253, 207, 155), -1)
        cv2.circle(sheet, (650, 140), 90, (0, 255, 0), -1)
        cv2.circle(sheet, (400, 450), 90, (255, 0, 0), -1)
        cv2.imwrite(str(self.dir / "s.png"), sheet)
        studio.cut(self.dir / "s.png", self.dir / "art", ["red", "green", "blue"])
        for name, channel in (("blue", 0), ("green", 1), ("red", 2)):
            img = cv2.imread(str(self.dir / f"art/{name}.png"), cv2.IMREAD_UNCHANGED)
            self.assertEqual(img[img.shape[0] // 2, 25, channel], 255, name)
            self.assertEqual(img[0, 0, 3], 0)
        red = cv2.imread(str(self.dir / "art/red.png"), cv2.IMREAD_UNCHANGED)
        self.assertEqual(red[red.shape[0] // 2, red.shape[1] // 2, 3], 255, "enclosed areas must stay solid")
        with self.assertRaisesRegex(studio.StoryError, "found 3"):
            studio.cut(self.dir / "s.png", self.dir / "art", ["a", "b"])

    def test_voice_sets_the_timing_and_is_heard(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:duration=0.7",
                        str(self.dir / "v.wav")], check=True)
        f = self.story(size=[108, 192], lines=[{"seconds": 1}, {"voice": "v.wav"}],
                       sounds=[{"t": "L1", "file": "v.wav", "db": -20}])
        s = studio.Story(f)
        self.assertAlmostEqual(s.when("L2"), 1.3)
        self.assertAlmostEqual(s.when("L2.end-0.2"), 1.8)
        self.assertAlmostEqual(s.when("end"), 2.5)
        studio.render(f, self.dir / "o.mp4")
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.dir / "o.mp4"), "-ac", "1", "-ar", "8000",
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(pcm, np.int16).astype(float)
        rms = lambda t0, t1: np.sqrt((a[int(t0 * 8000):int(t1 * 8000)] ** 2).mean())
        self.assertGreater(rms(1.4, 1.9), 5 * rms(.2, .7))  # the effect sits well under the voice
        self.assertGreater(rms(.2, .7), 10)
        self.assertLess(rms(.95, 1.2), 5)

    def test_depth(self):
        s = studio.Story(self.story())
        self.assertEqual(s.project(100, 200, 3, (540, 960, 1))[:2], (100, 200))
        near, far = (s.project(540, 960, d, (640, 960, 1))[0] for d in (1, 4))
        self.assertAlmostEqual(near, 440)
        self.assertAlmostEqual(far, 515)

    def test_a_glide_starts_at_the_previous_key(self):
        keys = [{"t": 2, "y": 5}, {"t": 3, "x": 100, "ease": "linear"}]
        self.assertEqual([studio.track(keys, "x", 0, t) for t in (1, 2, 2.5, 3, 9)], [0, 0, 50, 100, 100])

    def test_clear_errors(self):
        for parts, message in (({"layers": [{"poses": "nope.png"}]}, "file not found"),
                               ({"layer": []}, "unknown story key"),
                               ({"shake": [{"t": "L9"}]}, "bad time"),
                               ({"camera": [{"t": 2, "zoom": 2}, {"t": 1, "zoom": 1}]}, "time order"),
                               ({"lines": []}, "at least one"),
                               ({"background": "blue"}, "#RRGGBB")):
            with self.subTest(message), self.assertRaisesRegex(studio.StoryError, message):
                studio.Story(self.story(**parts))


if __name__ == "__main__":
    unittest.main()
