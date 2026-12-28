import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np

import voice_view


def sample():
    fx = dict(name='drop', at=1.6, duration=.265, anchor_frame=40, duck_db=-2.52,
              reason='水珠落地')
    line = dict(text='它去哪了？', start=0, end=1.9, tone='好奇', speed=.97,
                pitch=.3, gain=-.5, pause_ms=240, focus='哪')
    shot = dict(shot=1, start=0, end=2.4, text=line['text'], delivery='轻声问',
                reason='先让人猜', phrases=[line], sound=fx, warnings=['注意读音'])
    return dict(title='一滴水', engine='测试', speaker='旁白', style='讲故事',
                preview=False, seconds=2.4, fps=25,
                summary=dict(shots=1, phrases=1, sounds=1, breaks=1),
                shots=[shot], warnings=['试听过渡'])


class VoiceViewTest(unittest.TestCase):
    def render(self, report, media=()):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            build = folder/'build'
            build.mkdir()
            for name in media:
                (build/name).touch()
            voice_view.write(folder, report)
            notes = (folder/'配音手记.txt').read_text(encoding='utf-8')
            html = (folder/'配音台.html').read_text(encoding='utf-8')
            self.assertNotIn(str(folder), html)
        data = json.loads(html.split('<script id="data" type="application/json">', 1)[1].split('</script>', 1)[0])
        return notes, html, data

    def test_offline_delivery(self):
        report = sample()
        notes, html, payload = self.render(report, ('film.mp4', 'mix.wav', 'narration.wav'))
        for value in ('交付版', '一滴水', '它去哪了？', '轻声问', '0.97 倍速', '+0.30 半音',
                      '-0.50 dB', '240 毫秒', '重读 哪', '水滴', '第 40 帧', '-2.52 dB',
                      '水珠落地', '先让人猜', '注意读音', '试听过渡'):
            self.assertIn(value, notes)
        self.assertEqual(payload['report'], report)
        self.assertEqual(payload['media'], dict(film=True, mix=True, dry=True))
        self.assertIn("default-src 'none'", html)
        self.assertNotIn('innerHTML', html)
        for name in ('film.mp4', 'narration.wav', 'mix.wav'):
            self.assertIn('build/'+name, html)

    def test_preview_absent_mix_or_partial_files(self):
        src = sample()
        src['preview'] = True
        src['shots'][0]['sound'] = dict(name='off', reason='留白')
        src['summary']['sounds'] = 0
        notes, _, data = self.render(src, ('film.mp4', 'narration.wav'))
        self.assertEqual(data['media'], dict(film=False, mix=False, dry=True))
        self.assertIn('预览', notes)
        self.assertIn('不加拟音', notes)
        self.assertNotIn('避让人声', notes)
        self.assertEqual(data['dry'], [])
        self.assertFalse(any(self.render(src)[2]['media'].values()))

    def test_safe_phrase_data(self):
        report = sample()
        bad = '</script><script>alert(0)</script><img src="https://invalid.invalid">'
        report['title'] = report['shots'][0]['phrases'][0]['text'] = bad
        _, html, data = self.render(report)
        self.assertNotIn(bad, html)
        self.assertEqual(html.count('</script>'), 2)
        self.assertEqual(data['report'], report)

    def test_signed_full_scale_and_partial_last_bin(self):
        with TemporaryDirectory() as tmp:
            fn = Path(tmp)/'voice.wav'
            samples = np.zeros(240*1000+1, dtype='<i2')
            samples[0], samples[240], samples[-1] = -32768, 32767, -16384
            with wave.open(str(fn), 'wb') as dest:
                dest.setparams((1, 2, 24000, 0, 'NONE', 'NONE'))
                dest.writeframes(samples.tobytes())
            peaks = voice_view._peaks(fn)
        self.assertEqual(peaks, [255, 255] + [0]*998 + [128])
