"""One dry timeline, offline. Use synthetic test signals, never the network."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

import continuous
import doubao_api
import doubao_timing
import dubbing
import listening
import pacing
import story_api
import studio


def fixture(text):
    # Non-uniform utterance lengths, non-integer frames and punctuation gaps.
    chunks = [np.zeros(1301)]
    words = []
    n = 1301
    for j,ch in enumerate(text):
        if ch.isalnum():
            size = 4040 + (j%4)*291
            w = np.arange(size)/24000
            chunk = np.sin(w*2*np.pi*(183+j%7*8))*4000*np.hanning(size)
            words.append(dict(word=ch,startTime=n/24000,endTime=(n+size)/24000))
        else:
            chunk = np.zeros(5501+j%5*822)
        n += len(chunk)
        chunks.append(chunk)
    return np.concatenate(chunks).astype('<i2'), [dict(text=text,words=words)]


class Story(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.capture=stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(redirect_stderr(self.capture))
        stack.enter_context(patch.object(story_api,'CACHE',self.root/'cache'))
        stack.enter_context(patch.object(doubao_api.http.client,'HTTPSConnection',side_effect=AssertionError('network')))
        self.plan=studio.ROOT/'examples/moon-emotion.json'
        self.args=['--plan',str(self.plan),'--mode','doubao','--no-library','--continuous']
        self.text=''.join(s['text'] for s in json.loads(self.plan.read_bytes())['scenes'])
        self.pcm,self.events=fixture(self.text)
        self.post=stack.enter_context(patch.object(doubao_api,'synthesize',return_value=(b'DUMMY',self.events)))
        stack.enter_context(patch.object(doubao_timing,'_decode',return_value=self.pcm))
        stack.enter_context(patch.object(pacing,'retime',side_effect=AssertionError('must not stretch the timeline')))
        stack.enter_context(patch.object(listening,'_repair',side_effect=AssertionError('must not shorten speech')))
        stack.enter_context(patch.dict(os.environ,{'DOUBAO_TTS_API_KEY':'only-for-mocked-requests'}))

    def test_explicit_only(self):
        self.assertFalse(studio.arguments(['--quick','--plan',str(self.plan)]).continuous)
        for flags in (['--continuous'],['--continuous','--mode','local'],self.args+['--retakes','1']):
            with self.assertRaises(SystemExit):studio.arguments(['话题']+flags)
        self.assertTrue(studio.arguments(['话题']+self.args).listen)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ['story_api.py','story_desk.html','story_clock.py','story_desk.py']:
                (Path(tmp)/name).touch()
            self.assertEqual(studio.quick_plan(Path(tmp)).name,'candles.json')

    def test_direction(self):
        for bad in [[],{'speed':True},{'speed':.85},{'instruction':'坏\n句'},{'instruction':'啊'*101},{'key':'x'}]:
            with self.assertRaises(ValueError):dubbing.configure({'dubbing':dict(continuity=bad)})
        cfg=dubbing.compile_plan(dict(scenes=[dict(text='这是怎么回事？'),dict(text='我想通了。')],
                                     dubbing=dict(emotion=True)))
        self.assertIn('好奇',cfg['story_direction']['instruction'])
        self.assertLessEqual(len(cfg['story_direction']['instruction']),100)

    def run_preview(self):
        fresh=self.args+['--fresh-batch','offline']
        self.assertEqual(studio.main(['--check']+fresh),0,self.capture.getvalue())
        self.post.assert_not_called()
        token=self.capture.getvalue().split('本次清单确认码 ')[1].split()[0]
        result=self.root/'preview'
        self.assertEqual(studio.main(['故事','--preview']+fresh+['--approve-doubao',token,'-o',str(result)]),
                         0,self.capture.getvalue())
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.args[0],self.text)
        self.assertNotIn('only-for-mocked-requests',self.capture.getvalue())
        return result

    def test_preview_and_resume(self):
        result=self.run_preview()
        for file in ('连读台.html','复听台.html','审听台.html','配音凭证.json','连读记录.json'):
            self.assertTrue((result/file).is_file(),file)
        data=json.loads((result/'连读记录.json').read_bytes())
        proof=json.loads((result/'配音凭证.json').read_bytes())
        self.assertEqual(data['alignments'],{'word':8})
        self.assertTrue(data['original_pcm_verified'] and proof['all_new_api'])
        self.assertEqual(data['new_api'],1)
        self.assertEqual(json.loads((result/'审听记录.json').read_bytes())['summary']['new_api'],1)
        self.assertEqual(len({x['request_id'] for x in proof['shots']}),1)
        self.assertEqual(data['pcm_sha256'],hashlib.sha256(self.pcm.tobytes()).hexdigest())
        with wave.open(str(result/'build/narration.wav'),'rb') as src:
            self.assertEqual(src.readframes(len(self.pcm)),self.pcm.tobytes())
            self.assertEqual(src.readframes(24000),bytes(2*data['padding_samples']))
        self.assertLess(data['padding_samples'],1000)
        self.assertEqual(sum(len(r['marks']) for r in data['shots']),22)
        self.assertEqual(sum(s['end_sample']-s['start_sample'] for s in data['shots']),len(self.pcm))
        self.assertEqual(studio.main(['故事','--preview']+self.args+['--resume-batch','offline','-o',str(self.root/'again')]),0,
                         self.capture.getvalue())
        again=json.loads((self.root/'again/配音凭证.json').read_bytes())
        self.assertFalse(again['all_new_api'])
        self.assertEqual(again['new_api'],0)
        self.post.assert_called_once()

    def test_irregular_alignment_preserves_take(self):
        self.post.return_value=(b'DUMMY',[])
        root=self.run_preview()
        data=json.loads((root/'连读记录.json').read_bytes())
        self.assertEqual(data['alignments'],{'estimated':8})
        self.assertTrue(data['original_pcm_verified'])
        info=json.loads((root/'build/timeline.json').read_bytes())
        with wave.open(str(root/'build/narration.wav'),'wb') as dst:
            dst.setparams((1,2,24000,0,'NONE','NONE'))
            dst.writeframes(bytes(len(self.pcm)*2))
        with self.assertRaisesRegex(ValueError,'采样'):
            continuous.publish(root,info,True)
