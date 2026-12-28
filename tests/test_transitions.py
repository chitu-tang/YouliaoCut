"""Exercise real frame compositing, cache dependencies and timing."""
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import art
import cut
import transitions as tr


class Transitions(unittest.TestCase):
    def test_validation_and_short_shots(self):
        tr.validate({}, 0)
        tr.validate({"transition": {"type": "cut"}}, 0)
        for spec in (None, [], {"type": "bad"}, {"type": []}, {"type": "cut", "seconds": .3},
                     {"type": "cut", "extra": 1}, {"type": "wipe", "seconds": False},
                     {"type": "dissolve", "seconds": math.nan}, {"type": "push_left", "seconds": .85},
                     {"type": "iris", "center": [1]}, {"type": "iris", "center": [5000, 200]},
                     {"type": "iris", "center": [True, 10]}, {"type": "wipe", "center": [1, 2]}):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                tr.validate({"transition": spec}, 1)
        scene = {"transition": {"type": "iris", "center": [700, 500]}}
        with self.assertRaises(ValueError):
            tr.validate(scene, 0)
        tr.validate(scene, 1)
        self.assertEqual([tr.count(scene, fps, 40) for fps in (24, 25, 30)], [9, 9, 11])
        self.assertEqual([tr.count(scene, 24, n) for n in (2, 3, 4, 12)], [0, 0, 2, 6])

    def test_motion_and_mask_placement(self):
        old, new = (Image.new("RGB", (160, 90), color) for color in ("red", "blue"))
        red, blue = old.getpixel((0, 0)), new.getpixel((0, 0))
        for kind in tr.TYPES:
            spec = {"type": kind}
            self.assertEqual(tr.blend(old, new, spec, 1).tobytes(), new.tobytes())
            if kind != "cut":
                self.assertEqual(tr.blend(old, new, spec, 0).tobytes(), old.tobytes())
            mid = tr.blend(old, new, spec, .5)
            if kind in ("wipe", "push_left", "push_right"):
                self.assertEqual([mid.getpixel((x, 45)) for x in (10, 150)],
                                 [red, blue] if kind == "push_left" else [blue, red])
            elif kind == "dissolve":
                self.assertEqual(mid.getpixel((40, 20)), (127, 0, 127))
            elif kind == "cut":
                self.assertEqual(mid.tobytes(), new.tobytes())
        iris = tr.blend(old, new, {"type": "iris", "center": [240, 240]}, .3)
        self.assertEqual(iris.getpixel((20, 20)), blue)
        self.assertEqual(iris.getpixel((80, 45)), red)

    def test_clean_outgoing_and_single_overlay(self):
        red = Image.new("RGB", (art.W, art.H), "red")
        blue = Image.new("RGB", (art.W, art.H), "blue")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tail.png"
            frames = cut.frames({"kind": "old", "channel": "甲"}, {"start_frame": 0, "end_frame": 3},
                                [{"start": 0, "end": 1, "text": "第一句"}], 24, None,
                                {"old": lambda *args: red.copy()}, tail=path)
            last = list(frames)[-1]
            with Image.open(path) as clean:
                self.assertFalse(ImageChops.difference(clean, red).getbbox())
                self.assertTrue(ImageChops.difference(clean, last).getbbox())
                scene = {"kind": "new", "channel": "乙", "transition": {"type": "dissolve"},
                         "transition_frames": 2}
                cues = [{"start": 0, "end": 1, "text": "第二句"}]
                first = next(cut.frames(scene, {"start_frame": 3, "end_frame": 8}, cues, 24, None,
                                        {"new": lambda *args: blue.copy()}, incoming=clean))
                expected = art.overlay(Image.blend(red, blue, .5), scene, cues, 3/24)
                self.assertFalse(ImageChops.difference(first, expected).getbbox())

    def test_real_movie_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            out = folder / "build"
            project = folder / "test.json"
            with wave.open(str(folder / "voice.wav"), "wb") as w:
                w.setparams((1, 2, 24000, 0, "NONE", "NONE"))
                w.writeframes(struct.pack("<hh", 4000, -4000) * 12000)
            scenes = [dict(text="开始", image="a.png", fit="crop", start=0, end=.5, pause=0),
                      dict(text="结束", image="b.png", fit="crop", start=.5, end=1, pause=0)]
            Image.new("RGB", (160, 90), "red").save(folder / "a.png")
            Image.new("RGB", (160, 90), "blue").save(folder / "b.png")

            def render():
                project.write_text(json.dumps(dict(track="voice.wav", scenes=scenes)), encoding="utf-8")
                info = cut.run(project, out, height=720)
                self.assertEqual(info["frames"], 24)
                aac = subprocess.check_output(
                    ["ffmpeg", "-nostdin", "-v", "error", "-i", str(out / "film.mp4"),
                     "-map", "0:a:0", "-c:a", "copy", "-f", "adts", "pipe:1"])
                self.assertGreater(len(aac), 0)
                return aac, (out / "subtitles.srt").read_bytes()

            baseline = render()
            self.assertFalse((out / "transitions.jpg").exists())
            scenes[1]["transition"] = {"type": "push_left", "seconds": .25}
            self.assertEqual(render(), baseline)
            timeline = json.loads((out / "timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(timeline["scenes"][1]["transition_frames"], 6)
            with Image.open(out / "transitions.jpg") as page:
                self.assertEqual(page.size, (1500, 338))
                self.assertGreater(page.getpixel((510+60, 120))[0], 220)
                self.assertGreater(page.getpixel((510+420, 120))[2], 220)
            self.assertEqual(len(list((out / ".segments").glob("*.mp4"))), 3)
            Image.new("RGB", (160, 90), "lime").save(folder / "a.png")
            self.assertEqual(render(), baseline)
            self.assertEqual(len(list((out / ".segments").glob("*.mp4"))), 5)
            with Image.open(out / "transitions.jpg") as page:
                self.assertGreater(page.getpixel((510+60, 120))[1], 220)


if __name__ == "__main__":
    unittest.main()
