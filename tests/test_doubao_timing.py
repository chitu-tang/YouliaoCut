"""Offline tests for the Doubao whole-shot timing adapter. No account needed."""
from copy import deepcopy
import json
import shutil
import subprocess
import unittest
from unittest.mock import patch

import numpy as np

import doubao_timing as timing
import dubbing


def word(text, start, end):
    return {'word': text, 'startTime': start, 'endTime': end}


def parts():
    return [{'words': [word('池水', .05, .51), word('静了', .52, .95), word('。', 0, 0)]},
            {'words': [word('灯', 1.24, 1.42), word('亮了', 1.42, 1.90)]}]


def script(lines=('池水静了', '灯亮了')):
    shot = dict(text='池水静了。灯亮了！', captions=list(lines))
    return dubbing.compile_plan(dict(scenes=[shot], dubbing={}))['items'][0]


class ShotClock(unittest.TestCase):
    def setUp(self):
        self.samples = np.full(2 * timing.RATE, 1100, dtype='<i2')
        self.samples[24000:29760] = 0
        guard = patch.object(timing, '_decode', return_value=self.samples)
        guard.start()
        self.addCleanup(guard.stop)

    def test_word_seconds_across_events_keep_original_audio(self):
        item = script()
        original = deepcopy(item)
        take, result = timing.perform(b'fixture', parts(), item, '女声', 'test')
        self.assertEqual(item, original)
        self.assertIs(take, self.samples)
        self.assertFalse(np.any(take[24000:29760]))
        self.assertEqual(result['alignment'], 'word')
        self.assertEqual(result['marks'], [0., 1.2])
        self.assertEqual(result['engine'], '豆包语音 3.0')
        self.assertIsNone(result['sid'])
        self.assertEqual(result['voice_id'], 'test')
        self.assertEqual(len(result['phrases']), 1)
        self.assertEqual(result['phrases'][0]['text'], '池水静了。灯亮了！')
        self.assertEqual(result['phrases'][0]['end'], 2.)
        json.dumps(result, allow_nan=False)

    def test_word_split_and_one_line(self):
        item = script(('池水静', '了', '灯亮了'))
        _, detail = timing.perform(b'fixture', parts(), item, '女声', 'test')
        self.assertEqual(detail['marks'], [0., .695, 1.2])
        self.assertEqual(detail['alignment'], 'interpolated')
        self.assertIn('估算', ''.join(detail['warnings']))
        _, single = timing.perform(b'fixture', [], script(('池水静了灯亮了',)), '男声', 'test2')
        self.assertEqual(single['marks'], [0.])
        self.assertEqual(single['alignment'], 'single')

    def test_invalid_or_missing_alignment_snaps_near_pause(self):
        for bad in (None, [], [{}], parts()[:1], [{'words': ['池水']}],
                    [parts()[0], {'words': [word('灯亮了', 0., .6)]}],
                    [parts()[0], {'words': [word('灯亮了', 1230, 1440)]}],
                    [parts()[0], {'words': [word('灯亮了', 1.23, float('nan'))]}],
                    [parts()[0], {'words': [word('天亮了', 1.55, 1.99)]}]):
            with self.subTest(events=bad):
                _, detail = timing.perform(b'fixture', bad, script(), '女声', 'test')
                self.assertEqual(detail['marks'], [0., 1.2])
                self.assertEqual(detail['alignment'], 'estimated')
                self.assertIn('估算', ''.join(detail['warnings']))

    def test_dense_subtitles_keep_order_without_gaps(self):
        self.samples[:] = 500
        _, result = timing.perform(b'fixture', [], script('池水静了灯亮了'), '女声', 'test')
        times = result['marks'] + [2.]
        self.assertEqual(len(times), 8)
        self.assertTrue(all(b > a for a, b in zip(times, times[1:])))

    def test_silent_clip_fails(self):
        self.samples[:] = 0
        with self.assertRaisesRegex(ValueError, '人声'):
            timing.perform(b'fixture', parts(), script(), '男声', 'test')


@unittest.skipUnless(shutil.which('ffmpeg'), '需要 FFmpeg')
class Decoding(unittest.TestCase):
    def test_no_real_voice_or_network(self):
        raw = (3000 * np.sin(2 * np.pi * 250 * np.arange(24000) / 24000)).astype('<i2')
        enc = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 's16le', '-ac', '1',
                              '-ar', '24000', '-i', 'pipe:0', '-c:a', 'libmp3lame', '-f', 'mp3',
                              'pipe:1'], input=raw.tobytes(), capture_output=True)
        if enc.returncode:
            self.skipTest('需要 libmp3lame 编码器')
        take, detail = timing.perform(enc.stdout, [], script(), '女声', 'test')
        self.assertEqual(take.dtype, np.dtype('<i2'))
        self.assertTrue(.99 < len(take) / 24000 < 1.1)
        self.assertAlmostEqual(detail['phrases'][0]['end'], len(take) / 24000, places=6)
        for invalid in (b'', b'ID3 invalid'):
            with self.assertRaises(ValueError):
                timing.perform(invalid, [], script(), '女声', 'test')
