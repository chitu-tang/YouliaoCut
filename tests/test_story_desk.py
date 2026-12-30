"""Offline UI data checks with a generated waveform. No cached or remote takes."""
import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

import story_desk
import voice_review


class StoryDeskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base/'project'
        self.build = self.root/'build'
        self.build.mkdir(parents=True)
        self.info = dict(title='谁碰碎了月亮？', fps=24, scenes=[])
        self.story = dict(speaker='试音', source='api', request_id='not-for-the-page',
                          direction=dict(instruction='轻轻讲给孩子听。', speed=.99), shots=[])
        self.voice = dict(title=self.info['title'], engine='试音', speaker='试音', shots=[])
        take = np.zeros(24000, dtype='<i2')
        take[2400:19200] = 2400*np.sin(np.arange(16800)*.05)
        take[3500] = -32768
        with wave.open(str(self.build/'narration.wav'), 'wb') as w:
            w.setparams((1, 2, 24000, 0, 'NONE', ''))
            for i in range(4):
                w.writeframes(take.tobytes())
                timing = dict(start_frame=i*24, end_frame=(i+1)*24, mode='doubao')
                text = '等水面静下来。'
                cues = [dict(start=i, text='等水面'), dict(start=i+.51, text='静下来')]
                self.info['scenes'].append(dict(timing=timing, text=text, cues=cues))
                self.voice['shots'].append(dict(shot=i+1, text=text, delivery='期待'))
                self.story['shots'].append(dict(shot=i+1, first=i*24, last=(i+1)*24,
                                                marks=[0, .5], alignment='word', warnings=[],
                                                anchor=i+.11, cue_anchors=[i+.11, i+.55]))

    def dump(self, name, data):
        (self.root/name).write_text(json.dumps(data), encoding='utf-8')

    def render(self, preview=False):
        self.dump('voice.json', self.voice)
        self.dump('连读记录.json', self.story)
        voice_review.write(self.root, self.info, preview)
        story_desk.write(self.root, self.info, preview)
        page = (self.root/'连读台.html').read_text(encoding='utf-8')
        raw = page.split('type="application/json">')[1].split('</script>')[0]
        return json.loads(raw), page

    def test_measured_gaps_and_final_cut_clock(self):
        (self.build/'film.mp4').touch()
        data, page = self.render()
        self.assertEqual(data['regular'], [0, 1, 2])
        self.assertTrue(data['film'])
        row = data['shots'][2]
        self.assertEqual(row['gap_ms'], 300)
        self.assertEqual(row['cues'][1]['at'], 2.51)
        self.assertEqual(row['cues'][1]['anchor'], 2.55)
        self.assertEqual(row['start'], 2.)
        self.assertEqual(max(data['peaks']), 32768)
        self.assertIn('href="复听台.html"', page)
        self.assertNotIn('href="审听台.html"', page)
        self.assertFalse(self.render(True)[0]['film'])

    def test_regular_ignores_missing_and_extreme_intervals(self):
        def check(*values):
            return story_desk._regular([dict(gap_ms=n) for n in values] + [{}])
        self.assertEqual(check(300, 350), [])
        self.assertEqual(check(1, 2, 0), [])
        self.assertEqual(check(300, None, 300, 355, 360), [2, 3, 4])
        self.assertEqual(check(300, 390, 300), [])

    def test_estimates_mood_and_cache_are_distinct(self):
        self.story['source'] = 'batch'
        self.story['shots'][0].update(alignment='estimated', warnings=['字时待核'])
        self.dump('审听记录.json', dict(shots=[dict(text=r['text'], remaining=[dict(
            code='mood', reason='第一句可能偏悲伤')]) for r in self.voice['shots']]))
        data, page = self.render()
        self.assertEqual(data['source'], 'batch')
        self.assertIn('未新发请求', page)
        self.assertEqual(data['shots'][0]['alignment'], 'estimated')
        self.assertIn('字时待核', data['shots'][0]['notes'])
        self.assertIn('第一句可能偏悲伤', data['shots'][0]['notes'])

    def test_no_script_injection_remote_media_or_private_fields(self):
        attack = '</script><script>alert(1)</script> __NAV__'
        self.story['direction']['instruction'] = attack
        self.info['title'] = attack
        data, page = self.render()
        self.assertEqual(data['instruction'], attack)
        self.assertEqual(data['title'], attack)
        for value in (attack, 'not-for-the-page', str(self.base), 'innerHTML', 'fetch('):
            self.assertNotIn(value, page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("connect-src 'none'", page)

    def test_no_external_film_links(self):
        other = self.base/'other.mp4'
        other.touch()
        try:
            (self.build/'film.mp4').symlink_to(other)
        except OSError:
            self.skipTest('No symlink support')
        self.assertFalse(self.render()[0]['film'])

    def test_misaligned_story_fails(self):
        self.story['shots'][1]['first'] = 25
        with self.assertRaisesRegex(ValueError, '切点'):
            self.render()
        self.assertFalse((self.root/'连读台.html').exists())
