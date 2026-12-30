"""Measured listening cues, without voice models or cloud access."""
import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

import voice_review


RATE = 24000


def tone(ms, hz=200, amplitude=5400):
    t = np.arange(ms*(RATE//1000)) / RATE
    return (amplitude*np.sin(t*hz*2*np.pi)).astype('<i2')


def silence(ms):
    return np.zeros(ms*(RATE//1000),dtype='<i2')


def codes(shot):
    return {f['code'] for f in shot['flags']}


class VoiceReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.build = self.folder/'build'
        self.build.mkdir()

    def project(self, takes, *, text='旁白的语气怎样？', preview=False, rate=RATE,
                continuous=False, polished=False):
        timer=0
        info=dict(fps=25,scenes=[])
        voice=dict(title='一滴雨', engine='豆包语音 3.0', speaker='试音', shots=[])
        with wave.open(str(self.build/'narration.wav'),'wb') as dest:
            dest.setparams((1,2,rate,0,'NONE','NONE'))
            for i,take in enumerate(takes,1):
                dest.writeframes(take.tobytes())
                frame=timer+round(len(take)*25/RATE)
                tm=dict(start_frame=timer,end_frame=frame,mode='doubao',
                        continuous=continuous,polished=polished)
                info['scenes'].append(dict(timing=tm))
                timer=frame
                voice['shots'].append(dict(
                    shot=i,text=text,delivery='问句',alignment='word',
                    take=dict(source='api',request_id='trace-not-for-ui'),
                    direction=dict(emotion='好奇',instruction='轻轻问',speed=.96)))
        (self.folder/'voice.json').write_text(json.dumps(voice),encoding='utf-8')
        summary=voice_review.write(self.folder,info,preview)
        report=json.loads((self.folder/'voice-review.json').read_text(encoding='utf-8'))
        self.assertEqual(report['summary'],summary)
        return report

    def test_measured_gaps_exclude_intershot_silence(self):
        a=np.concatenate([tone(500),silence(300),tone(600),silence(200)])
        b=np.concatenate([silence(120),tone(600),silence(200)])
        report=self.project([a,b])
        x,y=report['shots']
        self.assertEqual(x['pauses'],[dict(at=.5,ms=300)])
        self.assertEqual(x['gap_ms'],320)
        self.assertEqual(y['tail_ms'],200)
        self.assertEqual(report['summary']['pauses'],1)
        self.assertEqual(x['source'],'api')
        self.assertEqual(y['emotion'],'好奇')
        self.assertEqual(y['instruction'],'轻轻问')
        self.assertNotIn('gap_ms',y)
        self.assertEqual(y['onset'],1.72)
        self.assertAlmostEqual(x['units_per_second'],7/1.4,places=2)

    def test_tone_vs_white_noise(self):
        t=tone(1600)
        noise=np.random.default_rng(3).normal(0,2000,len(t)).astype('<i2')
        x,y=self.project([t,noise])['shots']
        self.assertAlmostEqual(x['pitch']['median_hz'],200,delta=2)
        self.assertLess(x['pitch']['span_st'],.2)
        self.assertEqual(y['pitch'],{})
        self.assertIn('narrow',codes(x))
        self.assertNotIn('narrow',codes(y))
        self.assertIn('tight',codes(x))
        self.assertIn('ending',codes(y))

    def test_polished_gap_uses_final_word_clock_and_retains_breath_measurement(self):
        # A soft breath near the picture cut shortens the measured RMS gap.
        take=np.concatenate([tone(400),silence(1000),tone(80,amplitude=900),silence(40)])
        gap=dict(shot=1,next_shot=2,start=.4,end=2.4,before_ms=2000,
                 edited_start=.4,edited_end=1.52,after_ms=1120,breath=True)
        path=self.folder/'停连记录.json'
        path.write_text(json.dumps(dict(pauses=[gap])),encoding='utf-8')
        takes=[take,tone(800)]
        x,y=self.project(takes,continuous=True,polished=True)['shots']
        self.assertEqual((x['gap_ms'],x['level_gap_ms'],x['gap_source']),(1120,40,'word'))
        self.assertEqual((x['gap_start'],x['gap_end']),(.4,1.52))
        self.assertIn('gap',codes(x))
        self.assertNotIn('tight',codes(x))
        self.assertNotIn('gap_ms',y)
        self.assertIn('href="停连台.html"',(self.folder/'复听台.html').read_text(encoding='utf-8'))
        for continuous,polished in [(True,False),(False,True),(False,False)]:
            old=self.project(takes,continuous=continuous,polished=polished)['shots'][0]
            self.assertEqual(old['gap_ms'],40)
            self.assertNotIn('gap_source',old)
            self.assertIn('tight',codes(old))
            self.assertNotIn('href="停连台.html"',(self.folder/'复听台.html').read_text(encoding='utf-8'))

    def test_unavailable_or_inconsistent_times_do_not_override_levels(self):
        takes=[tone(800),tone(800)]
        path=self.folder/'停连记录.json'
        gap=dict(shot=1,next_shot=2,edited_start=.4,edited_end=.8,after_ms=400)
        for pauses in [[],[dict(gap,next_shot=1)],[dict(gap,after_ms=None)],
                       [dict(gap,edited_end=.6)],[dict(gap,edited_start=.1,edited_end=.5)],
                       [gap,gap]]:
            path.write_text(json.dumps(dict(pauses=pauses)),encoding='utf-8')
            x=self.project(takes,continuous=True,polished=True)['shots'][0]
            self.assertEqual((x['gap_ms'],x['gap_source']),(0,'level'))
            self.assertIn('tight',codes(x))
        path.write_text('{',encoding='utf-8')
        x=self.project(takes,continuous=True,polished=True)['shots'][0]
        self.assertNotIn('gap_source',x)
        self.assertIn('tight',codes(x))

    def test_moving_pitch_and_repeated_endings(self):
        rising=np.concatenate([tone(800,160),tone(800,245),silence(200)])
        shots=self.project([rising]*3)['shots']
        self.assertGreater(shots[0]['pitch']['span_st'],5)
        self.assertNotIn('narrow',codes(shots[0]))
        self.assertNotIn('similar',codes(shots[1]))
        self.assertIn('similar',codes(shots[2]))

    def test_level_pause_gap_and_tail(self):
        a=np.concatenate([tone(400),silence(960),tone(400),silence(1200)])
        b=tone(800,amplitude=750)
        c=tone(800)
        c[-1]=4000
        x,y,z=self.project([a,b,c])['shots']
        self.assertTrue({'pause','gap'}<=codes(x))
        self.assertIn('level',codes(y))
        self.assertIn('edge',codes(z))

    def test_silent_audio_and_preview(self):
        (self.build/'film.mp4').touch()
        (self.build/'mix.wav').touch()
        (self.folder/'配音凭证.json').touch()
        report=self.project([silence(2000)],preview=True)
        self.assertEqual(report['media'],dict(film=False,mix=True,receipt=True))
        self.assertIn('quiet',codes(report['shots'][0]))
        self.assertEqual(report['summary']['flagged_shots'],1)
        self.assertNotIn('rms_dbfs',report['shots'][0])

    def test_markup_and_no_unlisted_metadata(self):
        attack='</script><script>alert(1)</script>'
        expected=self.project([tone(2000)],text=attack)
        html=(self.folder/'复听台.html').read_text(encoding='utf-8')
        data=html.split('type="application/json">')[1].split('</script>')[0]
        self.assertEqual(json.loads(data),expected)
        self.assertNotIn(attack,html)
        self.assertNotIn('trace-not-for-ui',html)
        self.assertNotIn('innerHTML',html)
        self.assertIn("default-src 'none'",html)
        self.assertNotIn(str(self.folder),html)

    def test_invalid_duration_stops(self):
        with self.assertRaisesRegex(ValueError,'长度不一致'):
            self.project([tone(1000)],rate=48000)
