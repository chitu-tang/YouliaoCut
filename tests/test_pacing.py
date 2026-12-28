from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

import numpy as np

import audience
import cut
import director
import motion
import pacing
import review
import soundstage


def sample():
    return json.loads((Path(__file__).resolve().parents[1]/'examples/pond.json').read_text(encoding='utf-8'))


class Direction(unittest.TestCase):
    def test_only_approved_alternatives(self):
        d=sample()
        before=deepcopy(d)
        chosen,rows=pacing.prepare(d)
        self.assertEqual(before,d)
        self.assertEqual([r['shot'] for r in rows if r['used']],[1,5,8])
        self.assertEqual(chosen['scenes'][0]['text'],rows[0]['candidate'])
        self.assertIn('pacing',director.brief('故事'))

    def test_comparison_mutes_and_old_default(self):
        d=sample()
        check,rows=pacing.prepare(pacing.configure(d,'report'))
        self.assertFalse(any(r['used'] for r in rows))
        self.assertEqual(check['scenes'][0]['text'],d['scenes'][0]['text'])
        soundless,_=pacing.prepare(pacing.configure(d,quiet=True))
        self.assertTrue(all(s['beat']['sound']=='off' for s in soundless['scenes']))
        self.assertIsNone(pacing.prepare(pacing.configure(d,'off'))[1])
        del d['pacing']
        self.assertIsNone(pacing.prepare(d)[1])

    def test_automatic_greeting(self):
        d=sample()
        s=d['scenes'][0]
        s['text']='大家好，'+s['text']
        s['captions'][0]='大家好'+s['captions'][0]
        del s['beat']['short']
        chosen,rows=pacing.prepare(d)
        self.assertTrue(rows[0]['used'])
        self.assertEqual(chosen['scenes'][0]['text'],s['text'][4:])

    def test_sensitive_roles_and_user_edits(self):
        d=sample()
        for kw in [dict(role='fact'),dict(role='math'),dict(basis=['a']),dict(effects=[]),
                   dict(pause=.5),dict(fade_out=1),dict(marks=[0,1])]:
            s=dict(d['scenes'][0],**kw)
            self.assertFalse(pacing._variant(s,s['beat'],d,1)[1])
        d['scenes'][0]['beat']['lock']=True
        chosen,rows=pacing.prepare(d)
        self.assertFalse(rows[0]['used'])
        self.assertEqual(chosen['scenes'][0]['beat']['sound'],'off')

    def test_disallow_numeric_scope_and_semantic_drift(self):
        d=sample()
        for old,new in [('表上显示的是-5度','表上是5度'),('有两滴水落进池塘','三滴水落下'),
                        ('只在晴天才可能看见','晴天能看见'),('水中小鱼看着月亮','兔子拔萝卜'),
                        ('猫没有咬月亮|小鱼咬到月亮','猫咬月亮|小鱼没有咬')]:
            s=dict(role='view',text=old.replace('|','。'),captions=old.split('|'))
            b=dict(kind='show',short=dict(text=new.replace('|','。'),captions=new.split('|'),why='更短'))
            self.assertFalse(pacing._variant(s,b,d,1)[1],old)

    def test_invalid_director_fields(self):
        for k,v in [('hold',float('nan')),('hold',2),('cue',3),('cue',True),
                    ('sound','other.wav'),('sync','late'),('lock',1),('short',None)]:
            d=sample()
            d['scenes'][0]['beat'][k]=v
            with self.assertRaises(ValueError):pacing.prepare(d)
        d=sample()
        d['scenes'][2]['audio']='voice.wav'
        with self.assertRaises(ValueError):pacing.prepare(d)

    def test_preserve_pcm_and_hold_last_caption(self):
        rate=24000
        for fps in (24,25,30):
            with TemporaryDirectory() as tmp:
                src=Path(tmp)/'voice.wav'
                pcm=np.zeros(4*rate,dtype='<i2')
                v=np.arange(rate,dtype='<i2')//3
                pcm[:rate]=v
                pcm[2*rate:3*rate]=-v
                with wave.open(str(src),'wb') as w:
                    w.setparams((1,2,rate,0,'NONE','NONE'))
                    w.writeframes(pcm.tobytes())
                tm=[dict(start_frame=i*2*fps,end_frame=(i*2+2)*fps,mode='local',speech_end=i*2+1) for i in range(2)]
                scenes=[dict(text='看月亮',kind='diagram',draw=[],beat=dict(kind='show',hold=.5)),
                        dict(text='再等等',kind='diagram',draw=[],beat=dict(kind='explain'))]
                t=pacing.retime(scenes,tm,src,fps)
                self.assertEqual(t[0]['hold_frames'],round(.5*fps))
                self.assertEqual(t[0]['end_frame'],t[1]['start_frame'])
                self.assertEqual(motion.span(t[0])+1+round(.5*fps),t[1]['start_frame'])
                with wave.open(str(src),'rb') as w:
                    self.assertEqual(w.getnframes(),t[-1]['end_frame']*rate//fps)
                    buf=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2')
                offset=t[1]['start_frame']*rate//fps
                np.testing.assert_array_equal(buf[:rate],v)
                np.testing.assert_array_equal(buf[offset:offset+rate],-v)
                self.assertTrue(np.all(buf[rate:offset]==0))
                cues=[[dict(end=1)]]
                pacing.sustain(cues,t,fps)
                self.assertEqual(cues[0][0]['end'],round(offset/rate,3))

    def test_motion_sync_ignores_long_decoration(self):
        tm=dict(start_frame=0,end_frame=97,speech_end=3.9,mode='local')
        s=dict(beat=dict(kind='show',sound='drop',cue=2,sync='end'),draw=[
            dict(op='circle',motion=dict(type='pulse',cue=[1,2],window=[0,.93])),
            dict(op='circle',motion=dict(type='slide',cue=[2,2],window=[.5,.76]))])
        cc=[dict(start=0,end=2),dict(start=2,end=3.9)]
        self.assertEqual(soundstage._event(s,tm,cc,24)['anchor_frame'],73)
        s['draw'][0]['motion']['window']=[0,1]
        self.assertEqual(soundstage._event(s,tm,cc,24)['anchor_frame'],73)

    def test_internal_draw_is_protected_except_bound_window(self):
        a=dict(number=1,kind='diagram',protected=[[0]],timing=dict(start_frame=0,end_frame=73),
               draw=[dict(op='group',children=[dict(op='circle',x=70,motion=dict(type='pop',cue=[1,1]))])],
               cues=[dict(start=0,end=1,text='水珠'),dict(start=1,end=3,text='落下')])
        motion.bind(a,a['timing'],a['cues'],24)
        b=deepcopy(a)
        b['cues'][0]['end']=b['cues'][1]['start']=1.2
        motion.bind(b,b['timing'],b['cues'],24)
        info=lambda s:dict(scenes=[s],frames=73,fps=24)
        review._guard(info(a),info(b))
        b['draw'][0]['children'][0]['x']=35
        with self.assertRaises(ValueError):review._guard(info(a),info(b))


class Viewing(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        (self.root/'build').mkdir()
        film=self.root/'build/film.mp4'
        film.write_bytes(b'demo')
        self.sha=cut.digest(film)
        rows=[dict(shot=i+1,start=4*i,end=4*(i+1),focus='落水') for i in range(2)]
        (self.root/'pace.json').write_text(json.dumps(dict(title='样本',seconds=8,film_sha256=self.sha,shots=rows)))
        self.row=dict(version=1,film=self.sha,opening='continue',seconds=4.5,reason='复看',finished=False)

    def put(self,i=0,**patch):
        f=self.root/(str(i)+'.json')
        f.write_text(json.dumps(dict(self.row,**patch)),encoding='utf-8')
        return f

    def test_map_exact_cut_and_understood(self):
        paths=[self.put(0,seconds=4),self.put(1,opening='clear',seconds=3),
               self.put(2,finished=True,seconds=8),self.put(3,opening='leave',seconds=.4)]
        msg=audience.summary(self.root,paths)
        self.assertIn('继续 2 份，停下 1 份，已经懂了 1 份',msg)
        self.assertIn('第 2 镜    1 份停下',msg)
        self.assertIn('第 1 镜    1 份停下',msg)
        with self.assertRaises(ValueError):audience.summary(self.root,paths*2)

    def test_bad_feedback_and_wrong_movie(self):
        for patch in [dict(seconds=float('nan')),dict(film='another cut'),dict(finished=True),
                      dict(seconds=10),dict(opening='clear'),dict(seconds=1),dict(reason='a'*161)]:
            with self.assertRaises(ValueError):audience.summary(self.root,[self.put(**patch)])
        (self.root/'build/film.mp4').write_bytes(b'edited')
        with self.assertRaises(ValueError):audience.summary(self.root,[self.put()])
