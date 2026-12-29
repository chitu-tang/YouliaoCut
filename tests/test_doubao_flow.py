"""Fully offline, including the credential, pricing and consent boundaries."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import doubao
import doubao_api as api
import doubao_probe as probe
import doubao_timing as timing
import dubbing
import studio


class Flow(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.home=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.logs=stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(redirect_stderr(self.logs))
        stack.enter_context(patch.object(doubao,'CACHE',self.home/'cache'))
        self.net=stack.enter_context(patch.object(api,'synthesize',return_value=(b'fixture',[])))
        stack.enter_context(patch.object(timing,'_decode',return_value=np.full(48000,1200,dtype='<i2')))
        stack.enter_context(patch.object(api.http.client,'HTTPSConnection',side_effect=AssertionError('network forbidden')))
        stack.enter_context(patch.object(studio.sys.stdin,'isatty',return_value=False))
        self.key='never-save-test-value'
        stack.enter_context(patch.dict(os.environ,{'DOUBAO_TTS_API_KEY':self.key}))
        self.scenes=[dict(text=probe.LINE),dict(text='往天上一指。'),dict(text=probe.LINE)]
        self.plan=studio.ROOT/'examples/moonlight.json'

    def run_audio(self,voice='wenrou',token=None):
        config=dubbing.compile_plan(dict(scenes=self.scenes,dubbing={}))
        return doubao.prepare(self.scenes,self.home,24,config,voice,token)

    def test_offline_check_and_probe(self):
        self.assertEqual(probe.units(probe.LINE),24)
        self.assertEqual(probe.price(24),'0.0036')
        self.assertEqual(probe.probe(self.home,True),0)
        self.assertEqual(studio.main(['--check','--plan',str(self.plan),'--mode','doubao']),0)
        self.assertIn('150 个计费字符',self.logs.getvalue())
        self.assertIn('0.0225 元',self.logs.getvalue())
        self.net.assert_not_called()
        self.assertFalse(doubao.CACHE.exists())
        self.assertNotIn(self.key,self.logs.getvalue())

    def test_cancel_or_different_consent(self):
        with self.assertRaisesRegex(ValueError,'交互终端'):self.run_audio()
        with patch.object(studio.sys.stdin,'isatty',return_value=True),patch('builtins.input',return_value=''):
            with self.assertRaisesRegex(ValueError,'已取消'):self.run_audio()
        _,code=doubao.quote(self.scenes)
        with self.assertRaisesRegex(ValueError,'确认码'):self.run_audio('youyou',code)
        self.scenes[0]['text']='改动了。'
        with self.assertRaisesRegex(ValueError,'确认码'):self.run_audio(token=code)
        self.net.assert_not_called()

    def test_reuse_and_no_secret(self):
        due,code=doubao.quote(self.scenes)
        self.assertEqual(len(due),2)
        times,_=self.run_audio(token=code)
        self.assertEqual(self.net.call_count,2)
        self.assertEqual({tm['mode'] for tm in times},{'doubao'})
        self.assertIsNone(doubao.quote(self.scenes)[1])
        with patch.object(doubao,'read_key',side_effect=AssertionError()):
            self.run_audio()
        self.assertEqual(self.net.call_count,2)
        self.assertNotIn(self.key,self.logs.getvalue())
        for f in doubao.CACHE.glob('*'):
            self.assertNotIn(self.key.encode(),f.read_bytes())
        self.assertEqual(len(doubao.quote(self.scenes,'youyou')[0]),2)

    def test_403_stops_whole_run(self):
        self.net.side_effect=api._failure(403,{'error':{'code':'forbidden'}})
        with self.assertRaisesRegex(ValueError,'403 forbidden'):
            self.run_audio(token=doubao.quote(self.scenes)[1])
        self.net.assert_called_once()
        self.assertFalse(list(doubao.CACHE.glob('*.pending')))

    def test_timeout_or_corrupt_cache_is_never_rebilled(self):
        self.net.side_effect=api.SeedError('未收到正常结束事件')
        with self.assertRaises(ValueError):self.run_audio(token=doubao.quote(self.scenes)[1])
        with self.assertRaisesRegex(ValueError,'未知'):doubao.quote(self.scenes)
        pending=next(doubao.CACHE.glob('*.pending'))
        pending.with_suffix('.json').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'损坏'):doubao.quote(self.scenes)
        self.net.assert_called_once()

    def test_preview_uses_selected_shots_and_reuses_successful_take(self):
        data=json.loads(self.plan.read_bytes())
        _,code=doubao.quote(data['scenes'])
        args=['月亮','--preview','--mode','doubao','--plan',str(self.plan),'--no-library']
        def synth(line,voice,key):
            self.assertNotIn('DOUBAO_TTS_API_KEY',os.environ)
            self.assertEqual(self.key,key)
            return (b'fixture',[])
        self.net.side_effect=synth
        for i in (0,1):
            out=self.home/str(i)
            extra=['--approve-doubao',code] if not i else []
            self.assertEqual(studio.main([*args,'-o',str(out),*extra]),0,self.logs.getvalue())
            report=json.loads((out/'voice.json').read_bytes())
            self.assertEqual(report['provider'],'doubao')
            self.assertEqual(report['speaker'],'温柔淑女 3.0')
            self.assertEqual([s['text'] for s in report['shots']],[s['text'] for s in data['scenes']])
            self.assertNotIn(self.key,(out/'project.json').read_text(encoding='utf-8'))
        self.assertEqual(self.net.call_count,5)
        self.assertNotIn(self.key,self.logs.getvalue())

    def test_no_implicit_cloud(self):
        args=['--plan',str(self.plan),'月亮','-o',str(self.home/'film')]
        with patch.object(studio,'build',return_value=self.home) as build:
            self.assertEqual(studio.main(args),0)
            self.assertIsNone(build.call_args.kwargs['cloud'])
            self.assertEqual(build.call_args.args[3],'auto')
        for extra in (['--speaker','3'],['--dub','off'],['--voice','abc']):
            with self.assertRaises(SystemExit):studio.arguments(args+['--mode','doubao']+extra)
        with self.assertRaises(SystemExit):studio.arguments(args+['--doubao-voice','wenrou'])
        self.net.assert_not_called()

    def test_probe_existing_or_ambiguous(self):
        with patch.object(studio.sys.stdin,'isatty',return_value=True),patch('builtins.input',return_value='YES'):
            self.assertEqual(probe.probe(self.home),0)
            self.assertEqual(probe.probe(self.home),0)
            self.net.assert_called_once()
            self.assertNotIn(self.key,(self.home/'验证结果.txt').read_text(encoding='utf-8'))
            another=self.home/'other'
            self.net.side_effect=api.SeedError('原请求未确认')
            with self.assertRaises(api.SeedError):probe.probe(another)
            with self.assertRaisesRegex(ValueError,'待核对'):probe.probe(another)
            self.assertEqual(self.net.call_count,2)
