"""Use synthetic PCM only. The two listening clocks need no provider files."""
import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

import pause_desk


class PauseDeskTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'工程'
        self.build = self.root/'build'
        self.build.mkdir(parents=True)
        self.raw = np.zeros(72000, dtype='<i2')
        self.raw[1200:21600] = 5000*np.sin(np.arange(20400)*.04)
        self.raw[50400:70000] = 9000*np.sin(np.arange(19600)*.02)
        self.raw[51000] = -32768
        self.edited = np.concatenate([self.raw[:30000], self.raw[39600:]])
        self.write_wav(self.root/'原声.wav', self.raw)
        self.write_wav(self.build/'narration.wav', np.pad(self.edited, (0, 600)))
        self.row = dict(shot=1, next_shot=2, kind='进入收尾', reason='保留换气',
                        left='风停了', right='瞧', action='trim', breath=True,
                        before_ms=1000, after_ms=600, start=1., end=2.,
                        edited_start=1., edited_end=1.6, cut=[30000, 39600],
                        extra='private')
        self.info = dict(title='听风', fps=24)
        self.report = dict(rate=24000, original_samples=len(self.raw),
                           edited_samples=len(self.edited), cuts=[self.row['cut']],
                           warnings=[], pauses=[self.row], removed_ms=400,
                           new_api=1, verified=True, request_id='secret-value')

    def write_wav(self, path, pcm):
        with wave.open(str(path), 'wb') as w:
            w.setparams((1, 2, 24000, 0, 'NONE', ''))
            w.writeframes(pcm.tobytes())

    def render(self, preview=False):
        (self.root/'停连记录.json').write_text(json.dumps(self.report), encoding='utf-8')
        pause_desk.write(self.root, self.info, preview)
        page = (self.root/'停连台.html').read_text(encoding='utf-8')
        raw = page.split('type="application/json">')[1].split('</script>')[0]
        return json.loads(raw), page

    def test_two_clocks_and_padded_tail(self):
        (self.build/'film.mp4').touch()
        data, page = self.render()
        self.assertEqual(data['durations'], [3., 2.6])
        self.assertEqual(data['cuts'], [[1.25, 1.65]])
        self.assertEqual(data['pauses'][0]['after_ms'], 600)
        before, after = [bytes.fromhex(s) for s in data['waves']]
        self.assertEqual(len(before), 300)
        self.assertEqual(len(after), 260)
        self.assertEqual(max(after), 255)
        self.assertEqual(before[:125]+before[165:], after)
        self.assertTrue(data['film'])
        self.assertFalse(self.render(True)[0]['film'])
        self.assertIn('href="停连记录.json"', page)
        self.assertNotIn('href="审听台.html"', page)

    def test_empty_list_and_no_timing(self):
        self.report.update(cuts=[], removed_ms=0, new_api=0, edited_samples=len(self.raw),
                           warnings=['字时不足'])
        self.write_wav(self.build/'narration.wav', self.raw)
        self.row.update(start=None, end=None, edited_start=None, edited_end=None,
                        before_ms=None, after_ms=None, action='review', cut=None)
        data, _ = self.render()
        self.assertEqual(data['waves'][0], data['waves'][1])
        self.assertIsNone(data['pauses'][0]['edited_end'])
        self.report['pauses'] = []
        self.assertEqual(self.render()[0]['pauses'], [])

    def test_no_private_data_remote_links_or_html_injection(self):
        attack = '</script><img onerror="alert(1)">__NAV__'
        self.row['reason'] = self.info['title'] = attack
        self.report['warnings'] = [attack]
        data, page = self.render()
        self.assertEqual(data['pauses'][0]['reason'], attack)
        self.assertEqual(data['warnings'], [attack])
        for value in (attack, 'private', 'secret-value', 'innerHTML', 'fetch(', str(self.root)):
            self.assertNotIn(value, page)
        self.assertIn("connect-src 'none'", page)

    def test_refuse_foreign_track(self):
        other = self.root.parent/'external.wav'
        self.write_wav(other, self.edited)
        path = self.build/'narration.wav'
        path.unlink()
        try:
            path.symlink_to(other)
        except OSError:
            self.skipTest('No symlink support')
        with self.assertRaises(ValueError):
            self.render()

    def test_invalid_cuts_and_nonzero_padding(self):
        for cuts in ([[0, 100]], [[32000, 37000], [34000, 38600]], [[72000, 81600]]):
            self.report['cuts'] = cuts
            with self.assertRaises(ValueError):
                self.render()
        self.report['cuts'] = [self.row['cut']]
        self.write_wav(self.build/'narration.wav', np.pad(self.edited, (0, 1), constant_values=5))
        with self.assertRaises(ValueError):
            self.render()
