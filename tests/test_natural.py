"""Natural narration remains opt-in, offline, and aligned to the displayed text."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import dubbing
from mandarin import Frontend
from voice_model import RATE


def two_phrases(pause=310):
    scene=dict(text='水静了。谁来了？',captions=['水静了','谁来了'],
               delivery=dict(cues=[dict(cue=1,pause_ms=pause),dict(cue=2,tone='curious')]))
    return dict(scenes=[scene],editorial=dict(mode='story'),dubbing=dict(natural=True))


class Natural(unittest.TestCase):
    def test_legacy_default_and_reopening(self):
        data=dict(scenes=[dict(text='月亮好圆。')],editorial=dict(mode='story'))
        self.assertIsNone(dubbing.compile_plan(data))
        old=dubbing.configure(data,mode='auto',speaker=3)
        old['dubbing']['speed']=.94
        before=deepcopy(old)
        natural=dubbing.configure(old,natural=True)
        self.assertEqual(old,before)
        self.assertEqual(dubbing.compile_plan(old)['sid'],3)
        self.assertNotIn('natural',dubbing.compile_plan(old))
        self.assertEqual(dubbing.compile_plan(natural)['sid'],33)
        self.assertEqual(dubbing.compile_plan(natural)['speed'],1)
        self.assertTrue(dubbing.enabled(dubbing.configure(data,natural=True)))
        custom=dubbing.configure(natural,speaker=19,natural=True)
        self.assertEqual(dubbing.configure(custom,natural=True),custom)
        self.assertEqual(dubbing.compile_plan(custom)['sid'],19)

    def test_invalid_profiles(self):
        for value in (None,0,1,'yes',[]):
            with self.subTest(value=value),self.assertRaises(ValueError):
                dubbing.configure(dict(dubbing=dict(natural=value)))
        with self.assertRaises(ValueError):
            dubbing.configure(two_phrases(),mode='off',natural=True)

    def test_merge_retains_every_character_and_caption(self):
        data=two_phrases()
        data['scenes'][0]['delivery']['cues']=[dict(cue=2,tone='curious',focus='谁')]
        item=dubbing.compile_plan(data)['items'][0]
        self.assertEqual(item['starts'],[0,4])
        self.assertEqual(len(item['groups']),1)
        self.assertEqual(item['groups'][0]['text'],data['scenes'][0]['text'])
        self.assertEqual(item['groups'][0]['focus'],'谁')
        self.assertEqual(item['groups'][0]['pitch'],0.)

    def test_explicit_speed_creates_separate_take(self):
        data=two_phrases(0)
        data['scenes'][0]['delivery']['cues'][1]['speed']=.86
        cfg=dubbing.compile_plan(data)
        item=cfg['items'][0]
        self.assertFalse(item['contextual'])
        self.assertEqual(len(item['groups']),2)
        self.assertLess(item['groups'][1]['speed'],item['groups'][0]['speed'])

    def test_one_take_retimed_in_a_real_quiet_window(self):
        cfg=dubbing.compile_plan(two_phrases(310))
        engine=Mock(names={'33':'local'})
        voice=np.full(RATE,.08)
        voice[10000:14000]=0
        offsets={0:0,1:3500,2:7100,3:10000,4:14000,5:17500,6:20500,7:23500}
        engine.take.return_value=(voice,offsets)
        with patch('numpy.interp',side_effect=AssertionError('本机连读不应再移调')):
            pcm,detail=dubbing.perform(engine,cfg,cfg['items'][0])
        engine.take.assert_called_once()
        self.assertEqual(engine.take.call_args.args[0],'水静了。谁来了？')
        self.assertTrue(engine.take.call_args.kwargs['natural'])
        a,b=detail['phrases']
        self.assertTrue(a['shared_take'] and b['shared_take'])
        self.assertAlmostEqual(b['start']-a['end'],.310,places=5)
        self.assertFalse(pcm[round(a['end']*RATE):round(b['start']*RATE)].any())
        self.assertAlmostEqual(detail['marks'][1],b['start']-.04,places=5)
        self.assertAlmostEqual(b['end'],len(pcm)/RATE,places=5)

    def test_no_slicing_through_voiced_audio(self):
        cfg=dubbing.compile_plan(two_phrases())
        engine=Mock(names={'33':'local'})
        raw=np.full(RATE,.08)
        offsets={0:0,1:3500,2:7100,3:10000,4:14000,5:17500,6:20500,7:23500}
        engine.take.side_effect=[(raw,offsets),(raw[:12000],{0:0}),(raw[:12000],{0:0})]
        pcm,detail=dubbing.perform(engine,cfg,cfg['items'][0])
        self.assertEqual([call.args[0] for call in engine.take.call_args_list],
                         ['水静了。谁来了？','水静了。','谁来了？'])
        self.assertEqual(len(pcm),RATE+310*(RATE//1000))
        self.assertFalse(any(part['shared_take'] for part in detail['phrases']))

    def test_readings_are_opt_in_and_user_overrides_win(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            words={'一':'ㄧ1','滴':'ㄉㄧ5','谁':'ㄕ为2','第':'ㄉㄧ4','雨':'ㄩ3'}
            tokens=sorted(set('ㄟ'+''.join(words.values())))
            (p/'tokens.txt').write_text(''.join(f'{t} {i}\n' for i,t in enumerate(tokens)),encoding='utf-8')
            (p/'lexicon-zh.txt').write_text(''.join(k+' '+' '.join(v)+'\n' for k,v in words.items()),encoding='utf-8')
            reader=Frontend(p)
            def sound(**opts):
                ids,_=reader.encode('谁一滴雨',**opts)
                return ''.join(tokens[i] for i in ids)
            self.assertEqual(sound(),'ㄕ为2ㄧ1ㄉㄧ5ㄩ3')
            self.assertEqual(sound(natural=True),'ㄕㄟ2ㄧ4ㄉㄧ1ㄩ3')
            self.assertEqual(sound(natural=True,readings={'滴':'第'}),'ㄕㄟ2ㄧ2ㄉㄧ4ㄩ3')
            self.assertEqual(sound(),'ㄕ为2ㄧ1ㄉㄧ5ㄩ3')

    def test_moon_example_fewer_restarts(self):
        data=json.loads((ROOT/'examples/moon-mix.json').read_text(encoding='utf-8'))
        legacy=dubbing.compile_plan(data)
        new=dubbing.compile_plan(dubbing.configure(data,natural=True))
        self.assertLess(sum(len(i['groups']) for i in new['items']),
                        sum(len(i['groups']) for i in legacy['items']))
        for shot,item in zip(data['scenes'],new['items']):
            self.assertEqual(''.join(g['text'] for g in item['groups']),shot['text'])
            self.assertEqual(len(item['starts']),len(shot['captions']))


if __name__=='__main__':
    unittest.main()
