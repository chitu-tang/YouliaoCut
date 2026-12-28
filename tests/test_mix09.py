"""Foley under directed voices, using only small synthetic waveforms."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np

import motion
import soundstage

RATE = soundstage.RATE


class DirectedFoley(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wav = Path(tmp.name)/'narration.wav'
        self.dry = np.full(4*RATE, 6000, dtype='<i2')
        self.scene = dict(number=1, beat=dict(kind='show', cue=2, sound='air'),
                          transition_frames=5, draw=[dict(op='group', children=[],
                          motion=dict(type='slide', cue=[2,2], **{'from': [200,0]}))])
        self.timing = dict(start_frame=0, end_frame=96, hold_frames=12,
                           speech_end=3.5, mode='local')
        self.cues = [dict(start=0, end=1, text='看这里'),
                     dict(start=1, end=3, text='箭头往前移动')]

    def render(self, **options):
        with wave.open(str(self.wav),'wb') as w:
            w.setparams((1,2,RATE,0,'NONE','NONE'))
            w.writeframes(self.dry.tobytes())
        motion.bind(self.scene, self.timing, self.cues, 24)
        orig = self.wav.read_bytes()
        out = soundstage.mix(self.wav, [self.scene], [self.timing], [self.cues], 24, **options)
        self.assertEqual(self.wav.read_bytes(), orig)
        e = self.scene['beat']['sound_actual']
        self.assertNotIn('_window', e)
        with wave.open(str(out),'rb') as w:
            self.assertEqual(w.getnframes(), len(self.dry))
            wet = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2')
        if e['name']!='off':
            start = round(RATE*e['at'])
            stop = start+round(RATE*e['duration'])
            self.assertGreaterEqual(start, RATE)
            self.assertLessEqual(stop, 3*RATE)
            self.assertTrue(np.array_equal(wet[:start], self.dry[:start]))
            self.assertTrue(np.array_equal(wet[stop:], self.dry[stop:]))
            self.assertTrue(np.any(wet[start:stop]!=self.dry[start:stop]))
        return e, wet

    def test_legacy_and_enhanced_are_both_reproducible(self):
        self.scene['draw'][0]['motion']['part'] = [.1,.82]
        e, old = self.render()
        replay, same = self.render(enhanced=False)
        self.assertEqual(e, replay)
        np.testing.assert_array_equal(old, same)
        for name in soundstage.DURATION:
            with self.subTest(sound=name):
                self.scene['beat']['sound'] = name
                a, first = self.render(enhanced=True)
                b, second = self.render(enhanced=True)
                self.assertEqual(a, b)
                self.assertEqual(a['name'], name)
                self.assertLess(a['peak_dbfs'], -9)
                self.assertLess(a['duck_db'], -4)
                np.testing.assert_array_equal(first, second)
                self.assertFalse(np.array_equal(first, old))

    def test_unpinned_flow_follows_real_pause_and_ignores_stale_hint(self):
        normal,_ = self.render(enhanced=True)
        self.timing['delivery'] = dict(phrases=[dict(start=1, end=1.96, pause_ms=160)])
        stale,_ = self.render(enhanced=True)
        self.assertEqual(normal, stale)
        self.dry[round(RATE*1.96):round(RATE*2.12)] = 0
        gap,_ = self.render(enhanced=True)
        self.assertGreater(gap['anchor_frame'], normal['anchor_frame'])
        self.assertIn('句间停顿', gap['reason'])
        self.assertGreater(gap['duck_db'], normal['duck_db'])
        del self.timing['delivery']
        measured,_ = self.render(enhanced=True)
        self.assertIn('人声较轻处', measured['reason'])
        self.assertEqual(measured['anchor_frame'], gap['anchor_frame'])

    def test_drop_landing_and_page_onset_stay_on_bound_frames(self):
        self.scene['draw'][0]['motion']['part'] = [.25, .75]
        self.dry[round(RATE*1.66):round(RATE*2.3)] = 0
        for sound,sync,expected in [('drop','end',60), ('paper','start',36)]:
            self.scene['beat'].update(sound=sound, sync=sync)
            e,_ = self.render(enhanced=True)
            self.assertEqual(expected, e['anchor_frame'])
            self.assertAlmostEqual(e['at'], expected/24)
        self.cues[0]['end'] = self.cues[1]['start'] = 1.5
        changed,_ = self.render(enhanced=True)
        self.assertEqual(changed['anchor_frame'], 45)

    def test_no_space_after_drop_means_no_premature_sound(self):
        self.scene['beat'].update(sound='drop',sync='end')
        self.assertEqual(self.render(enhanced=True)[0]['name'],'off')

    def test_length_tracks_the_visible_movement(self):
        whole,_ = self.render(enhanced=True)
        self.scene['draw'][0]['motion']['part'] = [.25,.375]
        short,_ = self.render(enhanced=True)
        self.assertLess(short['duration'], whole['duration'])
        self.assertGreaterEqual(short['at'],1.5)
        self.assertLessEqual(short['at']+short['duration'],1.75)

    def test_peak_protection_and_passthrough(self):
        self.dry[::673] = 32767
        self.dry[12::673] = -32768
        e, wet = self.render(enhanced=True)
        self.assertEqual(e['name'], 'air')
        self.assertTrue(np.all(wet[::673]==32767))
        self.assertTrue(np.all(wet[12::673]==-32768))
        self.dry.fill(32767)
        self.assertEqual(self.render(enhanced=True)[0]['name'],'off')
        self.dry.fill(900)
        for mode in ['silent','audio']:
            self.timing['mode']=mode
            e, wet = self.render(enhanced=True)
            self.assertEqual(e['name'], 'off')
            np.testing.assert_array_equal(wet,self.dry)
        self.timing['mode']='local'
        self.scene['effects']=[dict(name='click',at=.3)]
        a, legacy = self.render()
        b, current = self.render(enhanced=True)
        self.assertEqual(a,b)
        self.assertEqual(b['name'],'off')
        np.testing.assert_array_equal(current,legacy)
