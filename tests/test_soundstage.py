import tempfile
from pathlib import Path
import unittest
import wave

import numpy as np

import foley
import motion
import soundstage


R = foley.RATE


class TestSoundstage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.wav = Path(folder.name)/'narration.wav'
        self.s = []
        self.tm = []
        self.lines = []

    def add(self, mode='local', sound='auto', kind='show', act='pop', hold=0):
        i = len(self.s)
        tm = dict(start_frame=i*96, end_frame=(i+1)*96, mode=mode,
                  speech_end=i*4+3.6, hold_frames=hold)
        cc = [dict(start=4*i, end=4*i+1.6, text='看左边'),
              dict(start=4*i+1.6, end=4*i+3.6, text='再看右边')]
        s = dict(beat=dict(sound=sound, kind=kind, cue=2), draw=[],
                 transition_frames=6, number=i+1)
        if act:
            s['draw'].append(dict(op='circle', motion=dict(type=act, cue=[2,2],part=[.1,.45])))
        self.s.append(s)
        self.tm.append(tm)
        self.lines.append(cc)
        return s

    def write(self, value=1600):
        with wave.open(str(self.wav),'wb') as dst:
            dst.setparams((1,2,R,0,'NONE','NONE'))
            dst.writeframes(np.full(len(self.tm)*4*R, value, '<i2').tobytes())
        self.dry = self.wav.read_bytes()

    def render(self):
        for s,tm,cc in zip(self.s,self.tm,self.lines):
            motion.bind(s, tm, cc, 24)
        out = soundstage.mix(self.wav,self.s,self.tm,self.lines,24)
        self.assertEqual(self.dry, self.wav.read_bytes())
        with wave.open(str(out),'rb') as src:
            self.assertEqual(src.getnframes(),len(self.s)*4*R)
            self.pcm = np.frombuffer(src.readframes(src.getnframes()),'<i2')
        self.events = [s['beat']['sound_actual'] for s in self.s]
        return out

    def test_each_texture_bounded_and_measured(self):
        for name in soundstage.DURATION:
            self.add(sound=name)
        self.write()
        a = self.render().read_bytes()
        for event,name in zip(self.events,soundstage.DURATION):
            self.assertEqual(event['name'],name)
            self.assertEqual(event['source'],'motion')
            self.assertLess(event['peak_dbfs'], -9)
            self.assertGreater(event['rms_dbfs'], -44)
            start = round(event['at']*R)
            n = round(event['duration']*R)
            self.assertTrue(np.any(self.pcm[start:start+n]!=1600))
            self.assertEqual(self.pcm[start-1],1600)
            self.assertEqual(self.pcm[start+n],1600)
        self.assertEqual(self.render().read_bytes(),a)

    def test_follow_reviewed_motion_and_cue(self):
        self.add()
        self.write()
        self.render()
        old = self.events[0]
        self.assertEqual(old['name'],'snap')
        self.lines[0][1]['start'] += .32
        self.lines[0][0]['end'] += .32
        self.render()
        self.assertGreater(self.events[0]['anchor_frame'],old['anchor_frame'])
        self.assertLess(self.events[0]['at'],3.6)
        self.s[0]['draw'][0]['motion']['part'] = [.78,.98]
        self.render()
        self.assertGreater(self.events[0]['at'],3.1)

    def test_original_narration_silent_skipped_and_quiet_by_default(self):
        for mode in ('audio','silent'):
            self.add(mode, 'snap')
        self.add()['audio'] = 'record.wav'
        self.add(kind='explain')
        self.add(sound='off')
        self.add(act=None)
        self.write()
        self.assertEqual(self.render(),self.wav)
        self.assertTrue(all(x['name']=='off' for x in self.events))

    def test_density_and_priority(self):
        for kind in ['show','show','turn','answer']:
            self.add(kind=kind)
        self.write()
        self.render()
        self.assertEqual([x['name'] for x in self.events], ['snap','off','off','snap'])

    def test_effects_passthrough_and_silent_mode(self):
        self.add()['effects'] = [dict(name='click',at=.2)]
        self.add('silent')['effects'] = [dict(name='door',at=.8)]
        self.write()
        self.assertEqual(self.render().name,'mix.wav')
        self.assertTrue(np.any(self.pcm[:R]!=1600))
        self.assertTrue(np.all(self.pcm[R:]==1600))
        self.assertEqual(self.events[0]['name'],'off')

    def test_avoid_transition_and_hold(self):
        self.add(sound='paper',act=None,hold=42)['transition_frames'] = 48
        self.add(sound='paper',act=None,hold=45)['transition_frames'] = 50
        self.write()
        self.render()
        self.assertEqual(self.events[0]['source'],'caption')
        self.assertEqual(self.events[0]['at'],2)
        self.assertLessEqual(self.events[0]['at'] + self.events[0]['duration'],2.25)
        self.assertEqual(self.events[1]['name'],'off')
        self.assertTrue(np.all(self.pcm[round(2.25*R):]==1600))

    def test_no_clipping_and_sidechain(self):
        self.add(sound='air')
        self.write(180)
        self.render()
        rms = self.events[0]['rms_dbfs']
        self.write(10000)
        self.render()
        self.assertLess(self.events[0]['rms_dbfs'], rms-4)
        self.write(32767)
        self.assertEqual(self.render(), self.wav)
        self.assertEqual(self.events[0]['name'],'off')

    def test_instant_switch(self):
        s = self.add(kind='turn', act=None)
        s['draw'] = [dict(op='circle', at=.67)]
        self.write()
        self.render()
        self.assertEqual(self.events[0]['anchor_frame'],64)
        self.assertEqual(self.events[0]['name'],'snap')

    def test_validation(self):
        s = self.add(sound='bad')
        self.write()
        with self.assertRaises(ValueError):
            self.render()
        s['beat'].update(sound='tap',cue=3)
        with self.assertRaises(ValueError):
            self.render()
