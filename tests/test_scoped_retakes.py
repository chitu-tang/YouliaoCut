"""End-to-end paid-call boundaries with no access to a real TTS endpoint."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest
from unittest.mock import patch
import numpy as np

import doubao_directed as api
import dubbing
import ear
import listening
import retake
import studio


class Scoped(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.dest=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(api,'CACHE',self.dest/'cache'))
        stack.enter_context(patch.object(api.api.http.client,'HTTPSConnection',side_effect=AssertionError('no network')))
        stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(patch.object(api.sys.stdin,'isatty',return_value=False))
        self.sent=stack.enter_context(patch.object(api.api,'synthesize',side_effect=self.synth))
        stack.enter_context(patch('doubao_timing._decode',side_effect=self.audio))
        self.config=dubbing.compile_plan(dict(scenes=[dict(text='今天会下雨吗？'),dict(text='我们回家吧。')],dubbing={'emotion':True}))
        self.scenes=[dict(text='今天会下雨吗？'),dict(text='我们回家吧。')]
        self.item=self.config['items'][0]
        self.item['direction']['instruction']='尾音轻轻上扬'
        self.calls=0
        self.listen=stack.enter_context(patch.object(ear,'inspect',side_effect=self.inspect))
        self.weak=True
        self.after=1.2
        self.key='test-credential-opaque'
        self.fail=False

    def synth(self,text,vid,key,**kw):
        self.assertEqual(key,self.key)
        self.calls+=1
        if self.calls==3 and self.fail:raise api.api._failure(403,{})
        return bytes([self.calls]),[]

    @staticmethod
    def audio(mp):
        return (np.sin(np.arange(48000)*.08)*(3500+mp[0]*100)).astype('<i2')

    def inspect(self,pcm,text,direction,words):
        first=np.array_equal(pcm,self.audio(bytes([1])))
        self.assertNotEqual(direction['origin'],'retake')
        findings=[]
        if first and self.weak:
            findings=[dict(level='retake',reason='低于目标',code='rise',start=0.,end=2.,penalty=1.5)]
        return dict(pcm_sha256=hashlib.sha256(pcm.tobytes()).hexdigest(),findings=findings,aligned=True,
                    metrics=dict(rms_dbfs=-19,tail_vs_median_st=-3.1 if first else self.after))

    def quote(self,limit=1,resume=False):
        return api.quote(self.scenes,self.config,retakes=limit,
                         **({'resume':'demo'} if resume else {'fresh':'demo'}))

    def prepare(self,limit=1,resume=False,approval='automatic'):
        listener=listening.Listener(limit)
        path=self.dest/('run'+str(len(list(self.dest.glob('run*')))))/'build'
        path.mkdir(parents=True)
        if approval=='automatic':approval=self.quote(limit,resume)['token']
        api.prepare(self.scenes,path,24,self.config,approval=approval,credential=self.key,listener=listener,
                    **({'resume':'demo'} if resume else {'fresh':'demo'}))
        return listener.rows

    def test_approval_binds_optional_readings_and_limit(self):
        first=self.quote(0)['token']
        self.assertNotEqual(first,self.quote()['token'])
        self.assertNotEqual(self.quote()['token'],self.quote(2)['token'])
        with self.assertRaisesRegex(ValueError,'不匹配'):self.prepare(approval=first)
        with self.assertRaisesRegex(ValueError,'未提交'):self.prepare(approval=None)
        self.assertFalse(api.CACHE.exists())
        self.sent.assert_not_called()

    def test_only_bad_shot_reissued_and_accepted(self):
        rows=self.prepare()
        self.assertEqual([x['result'] for x in rows],['accepted','kept'])
        self.assertEqual(self.calls,3)
        self.assertEqual(self.sent.call_args.args[0],self.scenes[0]['text'])
        self.assertEqual(self.sent.call_args.kwargs['direction']['origin'],'retake')
        self.assertNotEqual(rows[0]['candidate_take']['request_id'],rows[0]['original_take']['request_id'])
        for p in self.dest.rglob('*.json'):
            self.assertNotIn(self.key,p.read_text())

    def test_unplayable_optional_take_does_not_break_export_or_incur_retry(self):
        def decode(mp):
            if mp==bytes([3]):raise ValueError('malformed')
            return self.audio(mp)
        with patch('doubao_timing._decode',side_effect=decode):
            rows=self.prepare()
            self.assertEqual(rows[0]['result'],'reverted')
            self.assertEqual(rows[0]['candidate_source'],'api')
            self.assertIsNone(rows[0]['candidate'])
            self.prepare(resume=True)
            self.assertEqual(self.calls,3)

    def test_same_batch_resume_zero_charge(self):
        self.prepare()
        self.assertIsNone(self.quote(resume=True)['token'])
        rows=self.prepare(resume=True)
        self.assertEqual(rows[0]['candidate_source'],'batch')
        self.assertEqual(self.calls,3)
        with self.assertRaisesRegex(ValueError,'范围'):self.quote(2,True)

    def test_repair_rejection_preserves_first_take_and_resume_only_requests_alternative(self):
        self.fail=True
        with self.assertRaises(api.api.SeedError):self.prepare()
        self.assertEqual(len(self.quote(resume=True)['due']),0)
        self.assertEqual(list(self.quote(resume=True)['alternates']['due']),[1])
        rows=self.prepare(resume=True)
        self.assertEqual(self.calls,4)
        self.assertEqual(rows[0]['candidate_source'],'api')
        self.assertEqual(rows[1]['source'],'batch')

    def test_unknown_or_damaged_is_never_auto_resent(self):
        self.prepare()
        folder=api.CACHE/'batch-demo/retakes'
        (folder/'001.pending').touch()
        with self.assertRaisesRegex(ValueError,'状态未知'):self.quote(resume=True)
        self.assertEqual(self.calls,3)

    def test_no_automatic_charge_for_normal_shots(self):
        self.weak=False
        rows=self.prepare()
        self.assertEqual(self.calls,2)
        self.assertTrue(all(not x['candidate'] for x in rows))
        self.assertIsNone(self.quote(resume=True)['token'])

    def test_no_retake_without_authorized_budget(self):
        rows=self.prepare(0)
        self.assertEqual(self.calls,2)
        self.assertIsNone(rows[0]['candidate'])

    def test_threshold_noise_is_not_an_improvement(self):
        self.after=-2.95
        row=self.prepare()[0]
        self.assertEqual(row['result'],'reverted')
        self.assertEqual(row['initial']['pcm_sha256'],row['final']['pcm_sha256'])

    def test_mood_alone_cannot_trigger_retake(self):
        from types import SimpleNamespace
        model=SimpleNamespace(predict=lambda x:dict(confidence=.96,label='悲伤'))
        item=dict(self.item,direction=dict(self.item['direction'],emotion='开心'))
        r=listening._inspect(listening.Take(self.audio(b'a'),{}),item,model)
        self.assertEqual(r.report['findings'][0]['level'],'review')
        self.assertEqual(listening._priority(r),0)

    def test_cloud_missing_timestamps_never_wins(self):
        t=listening.Take(self.audio(b'a'),dict(voice_id='test'),report={'aligned':False})
        self.assertFalse(listening._choose(t,t,{})[0])

    def test_mood_sentence_boundaries_are_not_guessed(self):
        from types import SimpleNamespace
        pcm=self.audio(b'a')
        t=listening.Take(pcm,{},[('风',.1,.73),('雨',.9,1.8)],{'aligned':True})
        m=SimpleNamespace(predict=lambda x:dict(label='中性',confidence=.85,consistent=True))
        result=listening._sentences('风。雨？',t,m)
        self.assertEqual([x['start'] for x in result],[.1,.9])
        t.report['aligned']=False
        self.assertEqual(listening._sentences('风。雨？',t,m),[])

    def test_clock_inside_and_after_trims(self):
        cuts=[(12000,14400),(24000,26400)]
        self.assertEqual(listening._clock(.51,cuts),.5)
        self.assertEqual(listening._clock(1.5,cuts),1.3)

    def test_cli(self):
        a=studio.arguments(['故事','--mode','local','--retakes','2'])
        self.assertTrue(a.listen and a.emotion)
        b=studio.arguments(['故事','--mood'])
        self.assertTrue(b.mood and b.listen and b.retakes==0)
        self.assertTrue(studio.arguments(['--install-mood']).install_mood)

    def test_alternate_requires_locked_selection(self):
        p=self.quote()['alternates']
        p['folder'].parent.mkdir(parents=True)
        self.assertEqual(retake.select(p,[1,2]),[1])
        with self.assertRaises(ValueError):retake.fetch(p,2,self.key)
        self.sent.assert_not_called()
