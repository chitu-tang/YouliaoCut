"""Offline directed-voice checks. Block every real network connection."""
import base64
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

import numpy as np

import doubao_api as api
import doubao_directed as tts
import doubao_timing
import dubbing
import emotion
import studio


class Directed(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.out=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(tts,'CACHE',self.out/'cache'))
        stack.enter_context(patch.object(api.http.client,'HTTPSConnection',side_effect=AssertionError('network forbidden')))
        self.post=stack.enter_context(patch.object(api,'synthesize',return_value=(b'test bytes',[])))
        stack.enter_context(patch.object(doubao_timing,'_decode',return_value=np.full(48000,1500,dtype='<i2')))
        stack.enter_context(patch.object(studio.sys.stdin,'isatty',return_value=False))
        self.msg=stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(redirect_stderr(self.msg))
        self.secret='test-only-private-xyz'
        self.scenes=[dict(text=t) for t in ['小鱼游过来。','谁碰的？','谁碰的？']]
        self.config=dubbing.compile_plan(dict(scenes=self.scenes,dubbing=dict(emotion=True)))
        self.plan=studio.ROOT/'examples/moon-emotion.json'

    def quote(self,**kw):
        return tts.quote(self.scenes,self.config,**kw)

    def prepare(self,**kw):
        return tts.prepare(self.scenes,self.out,24,self.config,approval=self.quote(**kw)['token'],
                           credential=self.secret,**kw)[0]

    def test_profile_does_not_select_service(self):
        p=studio.arguments(['--emotion','--quick','--plan',str(self.plan)])
        self.assertEqual(p.mode,'local')
        for args in (['--fresh-batch','abc'],['--emotion','--dub','off'],['--emotion','--mode','say'],
                     ['--mode','doubao','--fresh-batch','..'],['--mode','doubao','--fresh-batch','a/b']):
            with self.assertRaises(SystemExit):studio.arguments(['月亮',*args])

    def test_experiment_preserves_original_script(self):
        new=json.loads(self.plan.read_bytes())
        old=json.loads((self.plan.parent/'moon-vision.json').read_bytes())
        for a,b in zip(new['scenes'],old['scenes']):
            a['delivery'].pop('acting')
            self.assertEqual(a,b)
        self.assertEqual(studio.main(['--check','--no-library','--plan',str(self.plan),
                                      '--mode','doubao','--fresh-batch','moon13']),0)
        self.assertIn('待发 8 次',self.msg.getvalue())
        self.assertIn('290 个计费字符',self.msg.getvalue())
        self.assertFalse(tts.CACHE.exists())
        self.post.assert_not_called()

    def test_automatic_direction_and_validation(self):
        fn=lambda **kw:emotion.direct(dict(text='你听。',delivery=dict(acting=kw)),'story')
        self.assertEqual(fn()['emotion'],'屏息')
        self.assertEqual(fn(instruction='轻声讲')['instruction'],'轻声讲')
        for bad in [dict(speed=True),dict(speed=2),dict(instruction='a\nb'),dict(emotion=''),dict(token='t')]:
            with self.assertRaises(ValueError):fn(**bad)

    def test_fresh_is_explicit_unique_and_per_shot(self):
        self.prepare()  # ordinary cache present
        self.assertTrue(all(t['delivery']['take']['source']=='cache' for t in self.prepare()))
        self.post.reset_mock()
        t=self.prepare(fresh='take1')
        self.assertEqual(self.post.call_count,3)
        entries=[tm['delivery']['take'] for tm in t]
        self.assertEqual(len({x['request_id'] for x in entries}),3)
        self.assertTrue(all(x['source']=='api' for x in entries))
        self.assertEqual(len({c.kwargs['session_id'] for c in self.post.call_args_list}),1)
        self.assertEqual([c.args[0] for c in self.post.call_args_list],[s['text'] for s in self.scenes])
        with self.assertRaisesRegex(ValueError,'已开始'):self.quote(fresh='take1')
        self.assertEqual(len(self.quote(fresh='take2')['due']),3)
        self.assertTrue(all(t['delivery']['take']['source']=='batch' for t in self.prepare(resume='take1')))
        self.assertEqual(self.post.call_count,3)
        self.assertNotIn(self.secret,self.msg.getvalue())
        for file in tts.CACHE.rglob('*'):
            if file.is_file():self.assertNotIn(self.secret.encode(),file.read_bytes())

    def test_token_binds_voice_direction_and_batch(self):
        code=self.quote(fresh='a')['token']
        self.assertNotEqual(code,self.quote(fresh='b')['token'])
        self.assertNotEqual(code,self.quote(fresh='a',choice='youyou')['token'])
        self.config['items'][0]['direction']['speed']=.98
        with self.assertRaisesRegex(ValueError,'确认码'):
            tts.prepare(self.scenes,self.out,24,self.config,approval=code,credential=self.secret,fresh='a')
        self.assertFalse(tts.CACHE.exists())
        self.post.assert_not_called()

    def test_cancellation_no_network_or_files(self):
        with self.assertRaisesRegex(ValueError,'未提交'):
            tts.prepare(self.scenes,self.out,24,self.config,fresh='a')
        self.post.assert_not_called()
        self.assertFalse(tts.CACHE.exists())

    def test_pending_blocks_rebilling(self):
        self.post.side_effect=api.SeedError('请求状态未知')
        with self.assertRaisesRegex(ValueError,'未知'):self.prepare(fresh='a')
        with self.assertRaisesRegex(ValueError,'未知'):self.quote(resume='a')
        self.post.assert_called_once()

    def test_resume_after_rejection_only_missing_shots(self):
        self.post.side_effect=[(b'first',[]),api._failure(403,{})]
        with self.assertRaisesRegex(ValueError,'403'):self.prepare(fresh='a')
        self.assertEqual(list(self.quote(resume='a')['due']),[2,3])
        self.post.side_effect=None
        result=self.prepare(resume='a')
        self.assertEqual([t['delivery']['take']['source'] for t in result],['batch','api','api'])
        self.assertEqual(self.post.call_count,4)
        self.config['items'][1]['direction']['instruction']='说慢点'
        with self.assertRaisesRegex(ValueError,'已变化'):self.quote(resume='a')

    def test_cli_preview_receipt(self):
        args=['月亮','--mode','doubao','--plan',str(self.plan),'--preview','--fresh-batch','episode','--no-library']
        self.assertEqual(studio.main(['--check',*args[1:5],*args[6:]]),0)
        token=self.msg.getvalue().split('本次清单确认码 ')[1].split()[0]
        dest=self.out/'preview'
        with patch.dict(studio.os.environ,{'DOUBAO_TTS_API_KEY':self.secret}):
            self.assertEqual(studio.main([*args,'--approve-doubao',token,'-o',str(dest)]),0,self.msg.getvalue())
        self.assertEqual(self.post.call_count,8)
        proof=json.loads((dest/'配音凭证.json').read_bytes())
        self.assertTrue(proof['all_new_api'])
        self.assertEqual(proof['counts'],dict(api=8))
        self.assertTrue((dest/'复听台.html').is_file())
        self.assertNotIn(self.secret,self.msg.getvalue())


class Wire(unittest.TestCase):
    def test_acting_separate_from_spoken_copy(self):
        rid,sid=str(uuid.uuid4()),str(uuid.uuid4())
        with patch.object(api.http.client,'HTTPSConnection') as client,patch.object(api,'_read',return_value=(b'data',[])):
            api.synthesize('听。',api._VOICES[0],'fixture-secret',direction=dict(
                speed=.95,instruction='轻声',internal='do-not-send'),request_id=rid,session_id=sid)
        args=client.return_value.request.call_args.args
        body=json.loads(args[2])
        self.assertEqual(args[3]['X-Request-Id'],rid)
        self.assertEqual(body['session_id'],sid)
        self.assertEqual(body['language_code'],'zh')
        self.assertTrue(body['enable_subtitle'])
        self.assertEqual(body['voice_settings'],dict(speed=.95,instructions=['轻声']))
        self.assertEqual(body['text'],'听。')
        self.assertFalse(body['enable_inline_tag'])
        self.assertNotIn('do-not-send',str(body))


if __name__=='__main__':
    unittest.main()
