"""Synthetic audio fixtures only. Check the embedded WAVs byte for byte."""
import base64
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import wave

import compare_flow as flow


def episode(n, story=False):
    parts = [bytes([i+1, 0]) * (3000 + 10*i + int(story)) + bytes(40) for i in range(n)]
    return SimpleNamespace(shots=[dict(text=str(i)) for i in range(n)], rate=24000,
                           parts=parts, title='月亮</script><i>', tag='v15' if story else 'v14',
                           engine='本机', speaker='音色', evidence={'mode':'story'} if story else {})


class Blind(unittest.TestCase):
    def test_offline_no_trimming_no_duplicate_audio(self):
        a, b = episode(8), episode(8, True)
        with TemporaryDirectory() as out:
            path = flow.write(a, b, Path(out))
            self.assertEqual(list(Path(out).iterdir()), [path])
            self.assertEqual(path.name, '连读盲听.html')
            html = path.read_text(encoding='utf-8')
        self.assertNotIn(a.title, html)
        raw = html.split('type="application/json">')[1].split('</script>')[0]
        payload = json.loads(raw)
        self.assertEqual(payload['title'], b.title)
        self.assertFalse(payload['identical'])
        self.assertIn('整篇连读', payload['versions'][1]['label'])
        self.assertIn('Math.random()', html)
        ranges = [(g['first'], g['end']) for g in payload['groups']]
        self.assertEqual(ranges, [(0, 2), (3, 5), (6, 8), (0, 8)])
        for v, ep in zip(payload['versions'], (a, b)):
            with wave.open(io.BytesIO(base64.b64decode(v['wav'])), 'rb') as w:
                self.assertEqual(w.getparams()[:3], (1, 2, 24000))
                pcm = w.readframes(w.getnframes())
            self.assertEqual(pcm, b''.join(ep.parts))
            for i, j in ranges:
                self.assertEqual(pcm[v['bounds'][i]:v['bounds'][j]], b''.join(ep.parts[i:j]))

    def test_short_episodes_do_not_duplicate_or_split_passages(self):
        for n in (2, 3, 4, 7, 30):
            ranges = [(x['first'], x['end']) for x in flow._groups(n)]
            self.assertEqual(len(ranges), len(set(ranges)))
            self.assertEqual(ranges[-1], (0, n))
            self.assertTrue(all(j-i == 2 for i,j in ranges[:-1]))

    def test_invalid_input_never_writes_page(self):
        for change in ('script', 'rate', 'duration', 'partial'):
            a, b = episode(3), episode(3, True)
            if change == 'script':
                a.shots[0]['text'] = '变更'
            elif change == 'rate':
                b.rate = 16000
            elif change == 'duration':
                b.parts[0] = bytes(24000*2*180)
            else:
                a.parts[1] = b'x'
            with TemporaryDirectory() as out:
                with self.assertRaises(ValueError):
                    flow.write(a, b, Path(out))
                self.assertFalse(list(Path(out).iterdir()))
