import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pace_view


def sample():
    return dict(title='给观众留一点时间', preview=False, seconds=4.0, fps=24,
                mode='auto', question='先看哪里？', payoff='看纸飞机。', warnings=[],
                summary=dict(shots=1, trimmed=1, saved_chars=2, sounds=1, holds=1),
                shots=[dict(shot=1, kind='show', label='演示', focus='先看它拐弯',
                            start=0, end=4, original='你看，纸飞机转弯了。', text='纸飞机转弯了。',
                            trim_reason='删去提示语', hold=.375, reason='看清落点', cue=1,
                            accent=1.75, sound=dict(name='paper', at=2.45, duration=.125,
                                                  reason='纸飞机折返'), warnings=['核对方向'])])


class PaceViewTest(unittest.TestCase):
    def render(self, report, files=()):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'build').mkdir()
            for name in files:
                (base / 'build' / name).touch()
            pace_view.write(base, report)
            html = (base / '导演台.html').read_text(encoding='utf-8')
            notes = (base / '导演手记.txt').read_text(encoding='utf-8')
        payload = html.split('<script id="data" type="application/json">', 1)[1].split('</script>', 1)[0]
        return notes, html, json.loads(payload)

    def test_notes_and_film(self):
        src = sample()
        notes, html, data = self.render(src)
        for value in ('原稿', '你看，纸飞机', '精简 1 镜', '1.75 秒', '定格 0.38 秒', '2.45 秒',
                      '删去提示语', '纸飞机折返', '核对方向', '看清落点'):
            self.assertIn(value, notes)
        self.assertEqual(data['report'], src)
        self.assertIn('build/film.mp4', html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn('innerHTML', html)

    def test_shorter_variant_not_used(self):
        src = sample()
        row = src['shots'][0]
        row.update(text=row['original'], candidate='转弯了。', used=False, trim_reason='保留原句')
        src['summary'].update(trimmed=0, saved_chars=0)
        notes, _, _ = self.render(src)
        self.assertIn('未采用短稿    转弯了。', notes)
        self.assertNotIn('原稿    ', notes)

    def test_script_breakout(self):
        src = sample()
        bad = '</script><script>alert(0)</script><img src="https://invalid.invalid">'
        src['title'] = src['shots'][0]['focus'] = bad
        _, html, data = self.render(src)
        self.assertNotIn(bad, html)
        self.assertEqual(data['report']['title'], bad)
        self.assertEqual(html.count('</script>'), 2)

    def test_preview_voice_or_missing_media(self):
        src = sample()
        src.update(preview=True, mode='report')
        src['shots'][0]['sound'] = dict(name='off', at=None, duration=0, reason='保留停顿')
        src['summary']['sounds'] = 0
        notes, _, data = self.render(src)
        self.assertIsNone(data['media']['audio'])
        self.assertEqual(data['media']['sheets'], [False])
        self.assertIn('只分析', notes)
        self.assertIn('不加拟音', notes)
        self.assertEqual(self.render(src, ['narration.wav'])[2]['media']['audio'], 'narration')

    def test_preview_paged_storyboard(self):
        src = sample()
        src.update(preview=True, seconds=200)
        src['summary']['shots'] = 50
        src['shots'] = [dict(src['shots'][0], shot=i+1, start=i*4, end=i*4+4)
                        for i in range(50)]
        _, _, data = self.render(src, ['narration.wav', 'mix.wav', 'storyboard.jpg', 'storyboard-2.jpg'])
        self.assertEqual(data['media'], dict(audio='mix', sheets=[True, True]))
        self.assertEqual(len(data['report']['shots']), 50)
