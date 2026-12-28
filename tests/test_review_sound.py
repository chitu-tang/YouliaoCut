"""Synthetic waveforms with known quiet spans, no model or network required."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_sound as review


RATE = 24000


def tone(level=6000):
    return np.rint(level*np.sin(2*np.pi*400*np.arange(2*RATE)/RATE)).astype('<i2')


def quiet(a, b):
    raw = tone()
    raw[round(a*RATE):round(b*RATE)] = 0
    return raw


def project(count=1, cut=1.):
    shots = []
    for i in range(count):
        t = 2*i
        shots.append(dict(number=i+1,
                          timing=dict(mode='local',start_frame=24*t,end_frame=24*(t+2),
                                      speech_end=t+2),
                          cues=[dict(start=t,end=t+cut,text='向前走'),
                                dict(start=t+cut,end=t+2,text='再回头')]))
    return dict(fps=24,frames=count*48,scenes=shots)


class ReviewSound(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.media = Path(tmp.name)

    def write(self,*signals):
        with wave.open(str(self.media/'narration.wav'),'wb') as f:
            f.setparams((1,2,RATE,0,'NONE','not compressed'))
            for pcm in signals:
                f.writeframes(pcm.astype('<i2').tobytes())

    def test_retime_early_line_once(self):
        self.write(tone(),quiet(.87,1.20))
        p = project(2)
        original = deepcopy(p)
        issue, = review.inspect(p,self.media)
        self.assertEqual(p,original)
        self.assertEqual((issue['code'],issue['shot'],issue['frame']), ('cue_pause',2,72))
        self.assertEqual((issue['from_s'],issue['to_s']),(3.,3.14))
        review.repair(p,json.loads(json.dumps([issue],allow_nan=False)))
        a,b = p['scenes'][1]['cues']
        self.assertEqual(a['end'],b['start'])
        self.assertEqual(a['end'],3.14)
        self.assertEqual(a['text']+b['text'],'向前走再回头')
        self.assertEqual(review.inspect(p,self.media),[])
        review.repair(p,[issue])
        self.assertEqual(b['start'],3.14)

    def test_voice_cut_uses_only_a_single_clear_pause(self):
        self.write(quiet(.70,.87))
        issue, = review.inspect(project(),self.media)
        self.assertEqual(issue['to_s'],.81)
        self.write(quiet(.70,.87)+quiet(1.17,1.38)-tone())
        self.assertEqual(review.inspect(project(),self.media),[])
        for pcm in [quiet(.95,1.05),quiet(.85,1.10),tone(),quiet(1.12,2)]:
            self.write(pcm)
            self.assertEqual(review.inspect(project(),self.media),[])

    def test_preserve_manual_sync_and_stale_changes(self):
        self.write(quiet(.90,1.20))
        row, = review.inspect(project(),self.media)
        for attr in [dict(marks=[0,1]),dict(caption_start=0),dict(caption_end=2)]:
            p=project()
            p['scenes'][0].update(attr)
            self.assertEqual(review.inspect(p,self.media),[])
            review.repair(p,[row])
            self.assertEqual(p['scenes'][0]['cues'][1]['start'],1.)
        p=project()
        p['scenes'][0]['timing']['mode']='audio'
        self.assertEqual(review.inspect(p,self.media),[])
        review.repair(p,[row])
        self.assertEqual(p['scenes'][0]['cues'][1]['start'],1.)
        p=project(cut=.98)
        review.repair(p,[row])
        self.assertEqual(p,project(cut=.98))

    def test_does_not_create_a_fast_flash_or_guess_syllables(self):
        self.write(quiet(.93,1.39))
        self.assertEqual(review.inspect(project(),self.media),[])
        self.write(tone())
        p=project(cut=.40)
        row,=review.inspect(p,self.media)
        self.assertEqual((row['code'],row['fix']),('cue_rush',''))
        review.repair(p,[row])
        self.assertEqual(p,project(cut=.40))

    def test_flash_rescued_by_nearby_pause_reports_original_timing(self):
        self.write(quiet(.54,.89))
        p=project(cut=.61)
        issues=review.inspect(p,self.media)
        self.assertEqual([r['code'] for r in issues],['cue_pause','cue_rush'])
        self.assertAlmostEqual(issues[1]['evidence']['seconds'],.61)
        review.repair(p,issues)
        self.assertEqual(review.inspect(p,self.media),[])
        self.assertEqual((p['scenes'][0]['cues'][0]['start'],
                          p['scenes'][0]['cues'][-1]['end']),(0.,2.))

    def test_speech_volume_robust_median_and_single_pass(self):
        p=project(3)
        self.write(tone(),tone(3000),tone())
        row,=review.inspect(p,self.media)
        self.assertEqual((row['code'],row['gain_db'],row['shot']),('voice_balance',6.,2))
        review.repair(p,[row])
        self.assertEqual(p['scenes'][1]['review_gain_db'],6)
        self.assertNotIn('review_gain_db',p['scenes'][0])
        self.assertFalse(review.inspect(p,self.media)[0]['fix'])
        self.write(tone(),tone(5986),tone())
        self.assertEqual(review.inspect(p,self.media),[])
        self.write(tone(),tone(11000),tone())
        row,=review.inspect(project(3),self.media)
        self.assertTrue(-6<=row['gain_db']<-4.5)

    def test_protect_peaks_and_avoid_small_changes(self):
        p=project(3)
        self.write(tone(),tone(5300),tone())
        self.assertEqual(review.inspect(p,self.media),[])
        signal=tone(3000)
        signal[10]=31500
        self.write(tone(),signal,tone())
        row,=review.inspect(p,self.media)
        self.assertEqual(row['fix'],'')
        review.repair(p,[row])
        self.assertEqual(p,project(3))
        for mode in ('audio','say'):
            p['scenes'][1]['timing']['mode']=mode
            self.assertEqual(review.inspect(p,self.media),[])

    def test_no_volume_guess_for_multiple_reference_speakers(self):
        self.write(tone(1700),tone(1800),tone(6400),tone(7000))
        issues=review.inspect(project(4),self.media)
        self.assertEqual(len(issues),4)
        self.assertFalse(any(r['fix'] for r in issues))
        self.write(tone(1800),tone(6500),tone(6700))
        row,=review.inspect(project(3),self.media)
        self.assertFalse(row['fix'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'requires FFmpeg')
    def test_real_encoded_track_is_not_ignored(self):
        self.write(tone())
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
                        'anullsrc=channel_layout=mono:sample_rate=24000','-t','2',
                        '-c:a','aac',str(self.media/'film.mp4')], check=True)
        issue,=review.inspect(project(),self.media)
        self.assertEqual((issue['code'],issue['fix']),('mix_quiet',''))

    def test_timeline_cannot_exceed_narration(self):
        self.write(tone())
        with self.assertRaises(ValueError):
            review.inspect(project(2),self.media)
