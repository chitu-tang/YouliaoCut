"""本地自编 SRT 和合成音频的导入、时间与文件保护检查。"""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import from_srt
import plan
import voice


SAMPLE = """1
00:00:00,105 --> 00:00:00,640
<i>雨停了。</i>

2
00:00:00,843 --> 00:00:01,206
远处的
灯亮了。

3
00:00:03.009 --> 00:00:03.603
风也小了。
"""


class ImportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        inputs = self.base / "素材"
        inputs.mkdir()
        self.srt, self.wav = inputs / "雨.srt", inputs / "test.wav"
        self.json = self.base / "test.json"
        self.srt.write_text(SAMPLE.replace("\n", "\r\n"), encoding="utf-8-sig")
        with wave.open(str(self.wav), "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            w.writeframes(b"\x01\x02" * (4 * 24000))

    def project(self, **kwargs):
        return from_srt.build_project(self.srt, self.wav, self.json, **kwargs)

    def test_cues_and_undisturbed_pauses(self):
        for fps in (24, 25, 30):
            p = self.project(fps=fps)
            scenes = p["scenes"]
            self.assertEqual((p["title"], p["track"]), ("雨", "素材/test.wav"))
            self.assertNotIn("channel", p)
            self.assertEqual([s["text"] for s in scenes], ["雨停了。", "远处的 灯亮了。", "风也小了。"])
            self.assertEqual(scenes[0]["start"], .105)
            self.assertEqual(scenes[-1]["end"], 3.603)
            for current, following in zip(scenes, scenes[1:]):
                self.assertEqual(current["end"], following["start"])
                frames = (current["end"] - current["start"]) * fps
                self.assertAlmostEqual(frames, round(frames))
            for scene, (start, end, _) in zip(scenes, from_srt.read_srt(self.srt)):
                self.assertLessEqual(scene["start"], start / 24000)
                self.assertGreaterEqual(scene["end"], end / 24000)
                self.assertEqual(scene["pause"], 0)
            tl, wav = voice.prepare(scenes, self.base, self.base, fps, track=p["track"])
            self.assertAlmostEqual(tl[-1]["speech_end"], 3.603 - .105)
            env = plan.quiet_times(wav)
            rows = [plan.captions(s, t, env, fps)[0] for s, t in zip(plan.plan(p), tl)]
            self.assertEqual([(r["start"], r["end"]) for r in rows],
                             [(0.0, .535), (.738, 1.101), (2.904, 3.498)])

    def test_gap_limit_and_video(self):
        movie = self.wav.with_suffix(".mov")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi",
                        "-i", "color=black:s=32x32:r=24:d=4", "-i", str(self.wav),
                        "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(movie)], check=True)
        args = [str(self.srt), str(movie), "-o", str(self.json), "--title", "小城",
                "--video", "--max-gap", "0.8", "--fps", "25"]
        with contextlib.redirect_stdout(io.StringIO()):
            from_srt.main(args)
        p = json.loads(self.json.read_text(encoding="utf-8"))
        self.assertEqual((p["title"], p["fps"]), ("小城", 25))
        a, b, c = p["scenes"]
        self.assertEqual(a["end"], b["start"])
        self.assertAlmostEqual(c["start"] - b["end"], 3.009 - 1.206 - .8)
        for s in p["scenes"]:
            self.assertEqual(s["video"], "素材/test.mov")
            self.assertEqual(s["video_start"], s["start"])
        tl, _ = voice.prepare(p["scenes"], self.base, self.base, 25, track=p["track"])
        self.assertAlmostEqual(tl[-1]["speech_end"], 3.603 - .105 - 1.003)

    def test_overlapping_captions_and_close_cuts(self):
        self.srt.write_text(SAMPLE.replace("00:00:00,843", "00:00:00,610"), encoding="utf-16")
        a, b = self.project(max_gap=0)["scenes"]
        self.assertEqual(a["text"], "雨停了。 远处的 灯亮了。")
        self.assertEqual((a["end"], b["start"]), (1.206, 3.009))

    def test_reorder_and_bad_range(self):
        p = self.project()
        p["scenes"].reverse()
        scenes = plan.plan(p)
        tl, wav = voice.prepare(scenes, self.base, self.base, p["fps"], track=p["track"])
        env = plan.quiet_times(wav)
        row = plan.captions(scenes[0], tl[0], env, p["fps"])[0]
        self.assertEqual(row["start"], round(scenes[0]["caption_start"], 3))
        self.assertAlmostEqual(row["end"] - row["start"], .594)
        scenes[0]["caption_end"] = 12
        with self.assertRaises(ValueError):
            plan.captions(scenes[0], tl[0], env, p["fps"])

    def test_reject_bad_input(self):
        for gap in (-.01, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.project(max_gap=gap)
        for data in ("", "1\n00:00:01,000 --> 00:00:00,200\n错", "1\n只有字", SAMPLE.replace(",843", ",099")):
            self.srt.write_text(data, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.project()

    def test_do_not_overwrite(self):
        self.json.write_text("保留", encoding="utf-8")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            from_srt.main([str(self.srt), str(self.wav), "-o", str(self.json)])
        self.assertEqual(self.json.read_text(encoding="utf-8"), "保留")
        for media in ("https://example.com/file", Path(__file__).resolve()):
            with self.assertRaises(ValueError):
                from_srt.build_project(self.srt, media, self.json)


if __name__ == "__main__":
    unittest.main()
