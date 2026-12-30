"""Only the explicitly installed model is used. No network, no private files."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mood_model as mm


def tone(n=mm.RATE, frequency=370):
    t = np.arange(n) / mm.RATE
    return np.rint(16000 * np.sin(2 * np.pi * frequency * t)).astype(np.int16)


class StubSession:
    def __init__(self, *outputs):
        self.outputs = iter(outputs)
        self.calls = []

    def run(self, names, feed):
        self.calls.append((names, feed['wav']))
        return [next(self.outputs)]


def fake(*outputs):
    m = mm.Model.__new__(mm.Model)
    m._session = StubSession(*outputs)
    return m


class MoodTests(unittest.TestCase):
    def test_model_never_downloads_implicitly(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mm, 'DIRECTORY', Path(tmp)), \
                patch.object(mm.subprocess, 'run', side_effect=AssertionError('network')):
            self.assertFalse(mm.installed())
            with self.assertRaisesRegex(RuntimeError, '安装'):
                mm.Model()
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_installer_is_pinned_atomic_and_strips_credentials(self):
        def download(cmd, check, env):
            self.assertTrue(check)
            self.assertIn('--proto-redir', cmd)
            self.assertEqual(cmd[-1], mm.URL)
            self.assertIn('/resolve/' + mm.REVISION + '/', mm.URL)
            self.assertNotIn('DOUBAO_TTS_API_KEY', env)
            self.assertNotIn('HF_TOKEN', env)
            Path(cmd[cmd.index('-o')+1]).write_bytes(b'abc')
        with tempfile.TemporaryDirectory() as tmp, patch.object(mm, 'DIRECTORY', Path(tmp)), \
                patch.object(mm, 'SHA256', hashlib.sha256(b'abc').hexdigest()), \
                patch.object(mm, 'SIZE', 3), patch.dict(mm.os.environ, {'HF_TOKEN':'x','DOUBAO_TTS_API_KEY':'x'}), \
                patch.object(mm.subprocess, 'run', side_effect=download) as downloader:
            mm._fetch()
            mm._fetch()
            self.assertEqual(downloader.call_count, 1)
            self.assertTrue(mm.installed())
            with patch.object(mm, 'SHA256', '0'*64):
                self.assertFalse(mm.installed())
                with self.assertRaisesRegex(RuntimeError, 'SHA-256'):
                    mm._fetch()
            self.assertEqual((Path(tmp)/mm.FILE).read_bytes(), b'abc')

    def test_install_link_guard(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mm, 'DIRECTORY', Path(tmp)/'link'), \
                patch.object(mm.subprocess, 'run', side_effect=AssertionError('network')):
            try:
                mm.DIRECTORY.symlink_to(tmp, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest('系统不支持创建目录符号链接')
            self.assertFalse(mm.installed())
            with self.assertRaises(RuntimeError):
                mm._fetch()

    def test_silence_dc_click_and_short_audio_are_unknown(self):
        m = fake()
        x = np.zeros(mm.WINDOW, dtype=np.int16)
        for data in [x, x+3000, tone(mm.RATE//2-1), np.empty(0, np.int16)]:
            r = m.predict(data)
            self.assertEqual((r['label'], r['confidence'], r['windows']), ('未知', 0., []))
            self.assertFalse(r['consistent'])
        x[78] = 32500
        self.assertEqual(m.predict(x)['label'], '未知')
        self.assertFalse(m._session.calls)

    def test_bad_pcm_rejected(self):
        m = fake()
        for x in (np.zeros((2, 24000), dtype=np.int16), np.ones(16000), tone(3).astype(np.uint16)):
            with self.assertRaises(ValueError):
                m.predict(x)

    def test_resample_and_pad(self):
        x = mm._resample(tone(frequency=500))
        self.assertEqual(x.shape, (1, 64000))
        self.assertEqual(x.dtype, np.float32)
        want = np.sin(2*np.pi*500*np.arange(16000)/16000)*16000/32768
        np.testing.assert_allclose(x[0, 40:15960], want[40:-40], atol=1e-4)
        self.assertFalse(x[0, 16000:].any())
        high = mm._resample(tone(frequency=10000))
        self.assertLess(abs(high[0, 40:15960]).max(), 0.001)

    def test_graph_output_is_already_softmax(self):
        m = fake([[.01, 0, 0, .97, .02, 0, 0, 0, 0]])
        r = m.predict(tone())
        self.assertEqual(r['label'], '开心')
        self.assertEqual(r['confidence'], .97)
        self.assertTrue(r['consistent'])
        self.assertAlmostEqual(sum(r['scores'].values()), 1.)
        self.assertEqual(r['windows'][0]['end'], 1.)
        self.assertEqual(m._session.calls[0][0], ['probs'])
        json.dumps(r, allow_nan=False)

    def test_window_coverage_and_conflicting_labels(self):
        m = fake([[0,0,0,0,.1,0,0,.9,0]], [[0,0,0,0,1,0,0,0,0]])
        r = m.predict(tone(6*mm.RATE))
        self.assertEqual(r['label'], '中性')
        self.assertAlmostEqual(r['confidence'], .55)
        self.assertAlmostEqual(r['scores']['惊讶'], .45)
        self.assertFalse(r['consistent'])
        self.assertEqual([(w['start'], w['end']) for w in r['windows']], [(0.,4.), (2.,6.)])
        for count in [mm.WINDOW, mm.WINDOW+1, 2*mm.WINDOW, 14*mm.RATE, 180*mm.RATE]:
            starts = mm._starts(count)
            self.assertEqual(starts[0], 0)
            self.assertEqual(starts[-1]+mm.WINDOW, count)
            self.assertTrue(all(0 < b-a <= mm.WINDOW for a,b in zip(starts, starts[1:])))

    def test_bad_probabilities_rejected(self):
        for y in [np.zeros((1,8)), [[-.1,1.1,0,0,0,0,0,0,0]], [[float('nan')]*9], [[0.]*9]]:
            with self.assertRaisesRegex(RuntimeError, '分类分数'):
                fake(y).predict(tone())

    def test_installed_cpu_model_offline(self):
        if not mm.installed():
            self.skipTest('未安装可选的情绪模型')
        with patch.object(mm.subprocess, 'run', side_effect=AssertionError('unexpected network')):
            mm.install()
            model = mm.Model()
            result = model.predict(tone())
            self.assertIs(model._session, mm.Model()._session)
            self.assertIn(result['label'], mm.LABELS)
            self.assertEqual(list(result['scores']), list(mm.LABELS))
            self.assertAlmostEqual(sum(result['scores'].values()), 1., places=5)
