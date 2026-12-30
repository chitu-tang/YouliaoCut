"""Offline pauses with an exact reference clock. Never reads production speech."""
from copy import deepcopy
import json
import unittest

import numpy as np

import dubbing
from pause_edit import RATE, optimize
from story_clock import map_story


def tone(duration):
    samples = np.arange(round(RATE*duration))
    return (5200*np.sin(2*np.pi*190*samples/RATE)).astype('<i2')


def word(text, a, b):
    return dict(word=text,startTime=a,endTime=b)


def pair(gap=1.8, punctuation='。', cross=True, first='关了灯'):
    end = 1+gap
    pcm = tone(end+1)
    pcm[RATE:round(RATE*end)] = 0
    left, right = first+punctuation,'就出发了。'
    scenes = ([dict(text=s,captions=[s]) for s in (left,right)] if cross else
              [dict(text=left+right,captions=[left,right])])
    events = [dict(text=left,words=[word(first,.05,1.),word(punctuation,1.,1.)]),
              dict(text=right,words=[word('就出发了',end,end+.9),word('。',end+.9,end+.9)])]
    return pcm,events,scenes


def compile_items(scenes):
    return dubbing.compile_plan(dict(dubbing={},scenes=scenes))['items']


def edit(pcm, events, scenes, **kwargs):
    return optimize(pcm,events,compile_items(scenes),scenes,'story',**kwargs)


class PauseEdit(unittest.TestCase):
    def test_original_samples_word_clock_and_punctuation(self):
        pcm,events,scenes = pair()
        old,raw = deepcopy(events),pcm.copy()
        edited,shifted,report = edit(pcm,events,scenes)
        [a,b], = report['cuts']
        row, = report['pauses']
        self.assertEqual((row['shot'],row['next_shot'],row['action']),(1,2,'trim'))
        self.assertEqual(row['cut'],[a,b])
        self.assertGreater(a,RATE*1.12)
        self.assertLess(b,RATE*2.68)
        self.assertEqual(row['before_ms'],1800)
        self.assertEqual(row['after_ms'],round((1.8-(b-a)/RATE)*1000))
        self.assertLessEqual(b-a,len(pcm)*.08)
        self.assertTrue(np.array_equal(raw,pcm))
        self.assertEqual(events,old)
        self.assertTrue(np.array_equal(edited,np.r_[raw[:a],raw[b:]]))
        self.assertEqual(shifted[0],events[0])
        for w,s in zip(events[1]['words'],shifted[1]['words']):
            for k in ('startTime','endTime'):
                self.assertAlmostEqual(w[k]-s[k],(b-a)/RATE)
        self.assertAlmostEqual(row['edited_end'],shifted[1]['words'][0]['startTime'])
        json.dumps(report,allow_nan=False)
        for fps in (24,25,30):
            rows = map_story(edited,shifted,compile_items(scenes),fps)
            self.assertEqual([r['alignment'] for r in rows],['word','word'])
            self.assertEqual(rows[0]['last'],rows[1]['first'])

    def test_sentence_comma_and_unmarked_long_gap_in_shot(self):
        for mark in ['。','，','']:
            pcm,events,scenes = pair(1.3,punctuation=mark,cross=False)
            row, = edit(pcm,events,scenes)[2]['pauses']
            self.assertEqual((row['shot'],row['next_shot'],row['action']),(1,1,'trim'))

    def test_semantic_targets_and_short_gaps(self):
        for args,kind in [(dict(punctuation='？'),'提问'),
                          (dict(first='你听'),'指定留白'),
                          (dict(gap=.55),'自然换气')]:
            row, = edit(*pair(**args))[2]['pauses']
            self.assertEqual(row['kind'],kind)
            if kind!='提问':
                self.assertEqual(row['action'],'keep')
                self.assertEqual(row['after_ms'],row['before_ms'])
        pcm,events,scenes = pair()
        scenes[0]['beat'] = dict(kind='show')
        self.assertEqual(edit(pcm,events,scenes)[2]['pauses'][0]['kind'],'画面停留')
        scenes[1]['beat'] = dict(kind='close')
        self.assertEqual(edit(pcm,events,scenes)[2]['pauses'][0]['kind'],'进入收尾')

    def test_protect_instructions_cues_and_foley(self):
        pcm,events,scenes = pair(cross=False)
        for guidance in ['说到「关了灯」停一拍。','说完“关了灯”后，留白。']:
            self.assertFalse(edit(pcm,events,scenes,instruction=guidance)[2]['cuts'])
        scenes[0]['delivery'] = dict(cues=[dict(cue=1,pause_ms=240)])
        self.assertFalse(edit(pcm,events,scenes)[2]['cuts'])
        del scenes[0]['delivery']
        scenes[0]['beat'] = dict(cue=2,sound='drop')
        self.assertFalse(edit(pcm,events,scenes)[2]['cuts'])

    def test_protect_soft_breath_and_tail(self):
        pcm,events,scenes = pair()
        start,stop = round(1.45*RATE),round(1.71*RATE)
        pcm[start:stop] = np.random.default_rng(13).normal(0,60,stop-start)
        pcm[RATE:RATE+4000] = tone(1)[:4000]//10
        output,_,report = edit(pcm,events,scenes)
        self.assertTrue(report['pauses'][0]['breath'])
        [a,b], = report['cuts']
        self.assertTrue(b<=start-.04*RATE or a>=stop+.04*RATE)
        self.assertGreater(a,RATE+4000)
        self.assertTrue(pcm[start:stop].tobytes() in output.tobytes())

    def test_noise_unsupported_seams_and_sustained_sound_are_not_cut(self):
        pcm,events,scenes = pair()
        for x in (tone(len(pcm)/RATE),np.maximum(170,pcm),pcm.copy()):
            if np.array_equal(x,pcm):
                x[RATE:round(2.8*RATE)] = np.random.default_rng(8).normal(0,42,round(1.8*RATE))
            output,_,report = edit(x,events,scenes)
            self.assertFalse(report['cuts'])
            self.assertEqual(report['pauses'][0]['action'],'review')
            self.assertTrue(np.array_equal(output,x))

    def test_invalid_clock_skips_whole_take_including_valid_prefix(self):
        pcm,events,scenes = pair()
        for broken in ([],None,['bad'],events[:1],events+[None],
                       events+[dict(words=[word('错',3.,3.2)])],
                       events[:1]+[dict(words=[word('就出发了',.02,.56)])],
                       events[:1]+[dict(words=[word('就出发了',float('nan'),3.)])]):
            output,_,report = edit(pcm,broken,scenes)
            self.assertFalse(report['cuts'])
            self.assertTrue(report['warnings'])
            self.assertTrue(np.array_equal(output,pcm))
            self.assertIsNone(report['pauses'][0]['before_ms'])
            json.dumps(report,allow_nan=False)

    def test_slow_offset_drift_does_not_erase_dc_free_pause(self):
        pcm,events,scenes = pair()
        low = pcm[RATE:round(2.8*RATE)]
        low[:] = (86+9*np.sin(2*np.pi*np.arange(len(low))/RATE)).astype('<i2')
        [a,b], = edit(pcm,events,scenes)[2]['cuts']
        self.assertLessEqual(abs(int(pcm[a-1])-int(pcm[b])),5)

    def test_unusually_long_wait_and_partial_word_need_review(self):
        pcm,events,scenes = pair(3.5)
        row, = edit(pcm,events,scenes)[2]['pauses']
        self.assertEqual((row['before_ms'],row['action'],row['cut']),(3500,'review',None))
        tied = [dict(words=[word('关了灯就出发了',0.,5.4)])]
        row, = edit(pcm,tied,scenes)[2]['pauses']
        self.assertEqual((row['before_ms'],row['action'],row['cut']),(None,'review',None))

    def test_many_pauses_total_limit_and_history(self):
        scenes = [dict(text='门开了。',captions=['门开了']) for _ in range(5)]
        events = [dict(words=[word('门开了',3*i,3*i+1)]) for i in range(5)]
        pcm = tone(13)
        for i in range(4):
            pcm[(i*3+1)*RATE:(i*3+3)*RATE] = 0
        edited,shifted,report = edit(pcm,events,scenes)
        removed = len(pcm)-len(edited)
        self.assertLessEqual(removed,len(pcm)*.08)
        self.assertGreaterEqual(len(report['cuts']),2)
        self.assertAlmostEqual(shifted[-1]['words'][0]['endTime'],len(edited)/RATE)
        for a,b in report['cuts']:
            self.assertLessEqual(b-a,RATE*.8)
        self.assertEqual(removed,sum(b-a for a,b in report['cuts']))
        self.assertEqual(report['pauses'][-1]['action'],'review')


if __name__ == '__main__':
    unittest.main()
