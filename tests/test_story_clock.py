"""Offline timing fixtures. No voice service, network, movie or private data."""
from copy import deepcopy
import json
import math
import unittest

import numpy as np

import dubbing
import ear
from mix import cue_frame
import plan
from story_clock import RATE, map_story


def word(text, a, b):
    return dict(word=text, startTime=a, endTime=b)


def track(seconds, *gaps):
    x = np.arange(round(seconds*RATE))
    pcm = (3500 * np.sin(x*220*2*np.pi/RATE)).astype('<i2')
    for a, b in gaps:
        pcm[round(a*RATE):round(b*RATE)] = 0
    return pcm


def compiled(scenes):
    return dubbing.compile_plan(dict(dubbing={}, scenes=scenes))['items']


class StoryClock(unittest.TestCase):
    def setUp(self):
        self.scenes = [dict(text='池水静了。', captions=['池水', '静了']),
                       dict(text='灯亮了！', captions=['灯亮了'])]
        self.items = compiled(self.scenes)
        self.events = [dict(text='池水静了。', words=[word('池水', .05, .44),
                            word('静了', .48, 1.), word('。', 1., 1.)]),
                       dict(text='灯亮了！', words=[word('灯', 1.50, 1.75),
                            word('亮了', 1.8, 2.25), word('！', 2.25, 2.25)])]
        self.pcm = track(2.313, (1, 1.5))

    def test_complete_take_survives_picture_boundaries(self):
        before = self.pcm.copy()
        events, items = deepcopy(self.events), deepcopy(self.items)
        for fps in (24, 25, 30):
            rows = map_story(self.pcm, events, items, fps)
            json.dumps(rows, allow_nan=False)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]['first'], 0)
            self.assertEqual(rows[0]['last'], rows[1]['first'])
            self.assertEqual(rows[1]['last'], math.ceil(len(before)*fps/RATE))
            self.assertEqual(rows[0]['cue_anchors'], [.05, .48])
            self.assertEqual(rows[1]['anchor'], 1.50)
            self.assertIn('气口', rows[1]['method'])
            self.assertTrue(0 <= rows[1]['lead_ms'] <= 90)
            chunks = []
            for scene, row in zip(self.scenes, rows):
                self.assertEqual(row['alignment'], 'word')
                a, b = row['first'], row['last']
                pcm = self.pcm[a*(RATE//fps):b*(RATE//fps)]
                chunks.append(pcm)
                self.assertTrue(ear.inspect(pcm, scene['text'], {}, row['words'])['aligned'])
                timing = dict(start_frame=a, end_frame=b, mode='doubao',
                              speech_end=a/fps+len(pcm)/RATE, delivery=row)
                cues = plan.captions(scene, timing, [], fps)
                self.assertEqual(len(cues), len(scene['captions']))
                for cue in cues[1:]:
                    self.assertTrue(a < cue_frame(cue['start'], fps) < b)
                self.assertTrue(all(c['end'] > c['start'] for c in cues))
            np.testing.assert_array_equal(np.concatenate(chunks), before)
        self.assertEqual(events, self.events)
        self.assertEqual(items, self.items)
        np.testing.assert_array_equal(self.pcm, before)

    def test_contiguous_voice_no_synthetic_pause(self):
        whole = [dict(words=[word('池水静了', 0, 1), word('灯亮了', 1, 1.91)])]
        a, b = map_story(track(2), whole, self.items, 24)
        self.assertEqual(a['last'], 24)
        self.assertEqual(b['first'], 24)
        self.assertEqual(b['words'], [('灯亮了', 0., .91)])
        self.assertEqual(a['alignment'], 'interpolated')
        self.assertEqual(a['cue_anchors'], [0., .5])
        self.assertTrue(a['words'])
        self.assertIn('估算', ''.join(a['warnings']))

    def test_shot_inside_one_word_is_not_a_real_voice_boundary(self):
        partial = [dict(words=[word('池水静了灯亮了', .1, 1.5)])]
        rows = map_story(track(1.55), partial, self.items, 25)
        self.assertAlmostEqual(rows[1]['anchor'], .9)
        for row in rows:
            self.assertEqual(row['alignment'], 'interpolated')
            self.assertIsNone(row['words'])

    def test_missing_or_restarted_clock_keeps_valid_prefix(self):
        bad = [[], [None], [{'words': ['灯']}],
               [dict(words=[word('灯亮了', 0., .54)])],
               [dict(words=[word('灯亮了', 1500., 2210.)])],
               [dict(words=[word('天亮了', 1.5, 2.1)])],
               [dict(words=[word('灯亮了', float('nan'), 2.1)])],
               [dict(words=[word('灯亮了', True, 2.1)])]]
        for tail in bad:
            with self.subTest(tail=tail):
                a, b = map_story(self.pcm, self.events[:1] + tail, self.items, 24)
                self.assertEqual(a['alignment'], 'word')
                self.assertEqual(b['alignment'], 'estimated')
                self.assertIsNone(b['words'])
                self.assertIn('估算', ''.join(b['warnings']))
                self.assertTrue(1.4 < b['first']/24 <= 1.5)

    def test_locate_blank_event_between_two_exact_anchors(self):
        scenes = self.scenes + [dict(text='夜深了。', captions=['夜深了'])]
        events = [self.events[0], dict(text='灯亮了！', words=[]),
                  dict(words=[word('夜深了', 3.5, 4.5)])]
        rows = map_story(track(4.7, (1, 1.5), (2.5, 3.5)), events, compiled(scenes), 24)
        self.assertEqual([r['alignment'] for r in rows], ['word', 'estimated', 'word'])
        self.assertEqual([r['anchor'] for r in rows], [.05, 1.5, 3.5])

    def test_no_word_information_uses_voiced_progress(self):
        for events in (None, [], [dict(words=[])], 'missing'):
            a, b = map_story(track(4.1, (1, 3.5)), events, self.items, 24)
            self.assertTrue(3.4 < b['first']/24 <= 3.5)
            self.assertEqual([a['alignment'], b['alignment']], ['estimated', 'estimated'])
            self.assertIsNone(a['words'])
            self.assertIsNone(b['words'])

    def test_plausible_text_but_clock_disagrees_with_recording(self):
        events = [dict(words=[word('池水静了', 0, .23), word('灯亮了', .25, .44)])]
        a, b = map_story(self.pcm, events, self.items, 24)
        self.assertEqual([a['alignment'], b['alignment']], ['estimated', 'estimated'])
        self.assertTrue(1.4 < b['first']/24 <= 1.5)
        events = self.events[:1]+[dict(words=[word('灯亮了', 1.5, 2.)])]
        a, b = map_story(track(5., (1, 4.)), events, self.items, 24)
        self.assertEqual(a['alignment'], 'word')
        self.assertEqual(b['alignment'], 'estimated')
        self.assertTrue(3.9 < b['first']/24 <= 4.)

    def test_bad_track_or_script(self):
        for pcm in (self.pcm[:, None], self.pcm.astype(float), self.pcm[:40], self.pcm*0,
                    self.pcm[:4000]):
            with self.subTest(shape=pcm.shape), self.assertRaises(ValueError):
                map_story(pcm, self.events, self.items, 24)
        for starts in ([], [0, 0], [1], [0, 80], [0, True], [0, 4]):
            with self.subTest(starts=starts), self.assertRaises(ValueError):
                map_story(self.pcm, self.events, [dict(self.items[0], starts=starts)], 24)
        for fps in (0, 24., 26, 60):
            with self.assertRaises(ValueError):
                map_story(self.pcm, self.events, self.items, fps)
