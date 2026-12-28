"""离线测试，不需要用户素材、系统语音或模型。"""
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice
import tts_local


class VoiceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name) / "input"
        self.out = self.base / "out"
        self.out.mkdir(parents=True)
        self.src = self.base / "三段 01.wav"
        # 每段 0.5 秒，用不同的频率和振幅识别实际剪出的内容。
        values = [int(amp * math.cos(i * 2 * math.pi * hz / voice.RATE))
                  for amp, hz in [(4000, 400), (9000, 800), (13000, 1200)]
                  for i in range(voice.RATE // 2)]
        with wave.open(str(self.src), "wb") as wav:
            wav.setparams((1, 2, voice.RATE, 0, "NONE", "not compressed"))
            wav.writeframes(struct.pack(f"<{len(values)}h", *values))

    def run_prepare(self, scenes, fps=25, **kwargs):
        timeline, wav_path = voice.prepare(scenes, self.base, self.out, fps, **kwargs)
        self.assertEqual(wav_path, self.out / "narration.wav")
        with wave.open(str(wav_path)) as wav:
            self.assertEqual(wav.getparams()[:3], (1, 2, 24000))
            n = wav.getnframes()
            self.assertEqual(n, round(24000 * timeline[-1]["end_frame"] / fps))
            samples = struct.unpack(f"<{n}h", wav.readframes(n))
        return timeline, samples

    def test_reordered_track(self):
        scenes = [dict(text="第三段", start=1, end=1.5, pause=0),
                  dict(text="第一段", start=0, end=0.5)]
        with patch.object(voice, "_decode", wraps=voice._decode) as decode:
            tl, samples = self.run_prepare(scenes, fps=30, track=self.src.name)
            self.assertEqual(decode.call_count, 1)
        self.assertEqual(tl[0], dict(start_frame=0, end_frame=15, speech_end=0.5, mode="audio"))
        self.assertEqual(tl[1], dict(start_frame=15, end_frame=50, speech_end=1.0, mode="audio"))
        self.assertEqual((samples[6000], samples[18000]), (13000, 4000))
        self.assertEqual(samples[11999:12001], (0, 0))
        self.assertFalse(any(samples[24000:]))

    def test_whole_file_and_single_clip(self):
        tl, samples = self.run_prepare([dict(text="全部", audio=self.src.name),
                                        dict(text="中间", audio=self.src.name, start=.5, end=1)])
        self.assertEqual(tl[0]["end_frame"], 42)
        self.assertEqual(tl[1]["start_frame"], 42)
        self.assertAlmostEqual(tl[1]["speech_end"], 2.18)
        self.assertFalse(any(samples[36000:40320]))
        self.assertEqual(samples[46320], 9000)

    def test_video_track(self):
        movie = self.base / "sample.mov"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:s=32x32:r=10:d=1.5", "-i", str(self.src),
                        "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(movie)], check=True)
        tl, samples = self.run_prepare([dict(text="影片音轨", audio=movie.name)])
        self.assertEqual(tl[0]["speech_end"], 1.5)
        self.assertEqual(samples[6000], 4000)

    def test_only_explicit_silent(self):
        with patch.object(tts_local, "verified_model", side_effect=RuntimeError("no model")), \
             patch.object(voice, "_say", side_effect=RuntimeError("no voice")), \
             patch.object(sys, "platform", "darwin"):
            with self.assertWarns(RuntimeWarning), self.assertRaises(RuntimeError):
                self.run_prepare([dict(text="无声不算成功")])
            with self.assertRaises(RuntimeError):
                self.run_prepare([dict(text="朗读")], mode="say")
            with self.assertRaises(RuntimeError):
                self.run_prepare([dict(text="本地")], mode="local")
            self.assertFalse((self.out / "narration.wav").exists())
            tl, samples = self.run_prepare([dict(text="静音演示")], mode="silent", fps=29.97)
            self.assertEqual(tl[0]["mode"], "silent")
            self.assertFalse(any(samples))

    def test_local_and_fallback(self):
        with patch.object(tts_local, "verified_model", return_value=Path("model")) as verify, \
             patch.object(tts_local, "narrate", return_value=self.src), \
             patch.object(voice, "_say", side_effect=AssertionError("不应需要系统朗读")):
            tl, samples = self.run_prepare([dict(text="配音"), dict(text="第二段")])
            self.assertEqual([scene["mode"] for scene in tl], ["local", "local"])
            self.assertTrue(any(samples))
            verify.assert_called_once()
        with patch.object(tts_local, "verified_model", side_effect=RuntimeError("no model")), \
             patch.object(voice, "_say", return_value=self.src), \
             patch.object(sys, "platform", "darwin"):
            with self.assertWarns(RuntimeWarning):
                tl, _ = self.run_prepare([dict(text="系统语音")])
            self.assertEqual(tl[0]["mode"], "say")
        with patch.object(tts_local, "verified_model", side_effect=RuntimeError("no model")), \
             patch.object(sys, "platform", "win32"):
            with self.assertRaisesRegex(RuntimeError, "no model"):
                self.run_prepare([dict(text="没有可以使用的引擎")])

    def test_silence_rejected(self):
        path = self.base / "silence.wav"
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            out.writeframes(bytes(22050 * 2))
        with self.assertRaises(RuntimeError):
            tts_local.check_wav(path)
        with patch.object(voice, "_say", return_value=path), self.assertRaises(RuntimeError):
            self.run_prepare([dict(text="无法听见")], mode="say")

    def test_local_offline_verification(self):
        with patch.object(tts_local, "DIRECTORY", self.base), \
             patch.object(tts_local.urllib.request, "urlopen", side_effect=AssertionError("离线时禁止下载")):
            with self.assertRaisesRegex(RuntimeError, "install"):
                tts_local.verified_model()
            (self.base / tts_local.MODEL).write_bytes(b"not a model")
            with self.assertRaisesRegex(RuntimeError, "install"):
                tts_local.verified_model()

    def test_local_synthesis_if_installed(self):
        if not (tts_local.DIRECTORY / tts_local.MODEL).is_file():
            self.skipTest("未安装普通话音色")
        with patch.object(tts_local.urllib.request, "urlopen", side_effect=AssertionError("no network")):
            tl, samples = self.run_prepare([dict(text="一二三，试试看。")], mode="local")
        self.assertEqual(tl[0]["mode"], "local")
        self.assertGreater(max(samples), 100)

    def test_invalid_clip_keeps_previous_output(self):
        target = self.out / "narration.wav"
        target.write_bytes(b"previous")
        for cut in [dict(start=-1, end=1), dict(start=0, end=1.51),
                    dict(start=1, end=1), dict(start=1, end=.9),
                    dict(start=0), dict(start=0, end=float("nan")),
                    dict(start=0, end=1, pause=-.1)]:
            with self.subTest(cut=cut), self.assertRaises(ValueError):
                self.run_prepare([dict(text="错误", **cut)], track=self.src.name)
        self.assertEqual(list(self.out.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b"previous")

    def test_path_checks(self):
        outside = self.base.parent / "outside.wav"
        outside.write_bytes(self.src.read_bytes())
        paths = ["../outside.wav", "https://example.com/a.wav", "file:audio", "."]
        try:
            (self.base / "link.wav").symlink_to(outside)
        except OSError:
            if sys.platform != "win32":
                raise
            # Windows may not grant symbolic-link creation in a regular user session.
        else:
            paths.append("link.wav")
        for path in paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.run_prepare([dict(text="越界", audio=path)])


if __name__ == "__main__":
    unittest.main()
