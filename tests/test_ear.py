"""Offline speech checks with known pauses, pitch and levels. No voice assets."""
import json
import unittest

import numpy as np

import ear


def voiced(ms=600, hz=200, gain=4000):
    t = np.arange(ms*24) / 24000
    return (gain*np.sin(2*np.pi*hz*t)).astype('<i2')


def quiet(ms=300):
    return np.zeros(ms*24, dtype='<i2')


def codes(report):
    return {f['code'] for f in report['findings']}


WORDS = [('春风', 0, .6), ('吹过', .9, 1.5)]
TEXT = '春风吹过。'


class EarTest(unittest.TestCase):
    def setUp(self):
        self.take = np.concatenate([voiced(), quiet(), voiced(hz=270)])

    def test_hole_requires_two_sources_of_evidence(self):
        report = ear.inspect(self.take, TEXT, {}, WORDS)
        self.assertTrue(report['aligned'])
        issue = report['findings'][0]
        self.assertEqual((issue['code'],issue['level']),('split','fix'))
        self.assertEqual((issue['start'],issue['end']),(.6,.9))
        self.assertIn('春风｜吹过', issue['reason'])
        self.assertIn('300', issue['reason'])
        before = self.take.copy()
        take, removed = ear.repair(self.take,json.loads(json.dumps(report,allow_nan=False)))
        [(a,b)] = removed
        self.assertGreater(a,.6*ear.RATE)
        self.assertLess(b,.9*ear.RATE)
        self.assertLessEqual(b-a,.14*ear.RATE)
        self.assertTrue(np.array_equal(self.take,before))
        self.assertTrue(np.array_equal(take,np.r_[before[:a],before[b:]]))
        delta = (b-a)/ear.RATE
        result = ear.inspect(take,TEXT,{},[WORDS[0],('吹过',.9-delta,1.5-delta)])
        self.assertLess(ear.score(result),ear.score(report))
        self.assertNotIn('split',codes(result))

    def test_no_waveform_hole_no_cut(self):
        report = ear.inspect(voiced(1500), TEXT, {}, WORDS)
        self.assertNotIn('split', codes(report))
        self.assertEqual(ear.repair(voiced(1500),report)[1], [])

    def test_no_edits_on_bad_or_partial_alignment(self):
        for words in (None, [], [('春风吹过',0,1.5)], [WORDS[0]], [WORDS[0],('停住',.9,1.5)],
                      [('春风',0,.99),WORDS[1]], [('春风',0,float('nan')),WORDS[1]],
                      [WORDS[0],('吹过',.9,3)], [WORDS[0],('吹过',.9,None)], [None]):
            with self.subTest(words=words):
                report = ear.inspect(self.take,TEXT,{},words)
                self.assertNotIn('split',codes(report))
                self.assertEqual(ear.repair(self.take,report)[1],[])

    def test_directed_or_punctuated_breaths_stay(self):
        for note in ('说到「春风」停一下','停半拍，再接着说','记得先换气','留两秒再继续','「风吹」要留一拍'):
            report = ear.inspect(self.take,TEXT,dict(instruction=note),WORDS)
            self.assertEqual(report['gaps'][0]['kind'],'directed')
            self.assertEqual(ear.repair(self.take,report)[1],[])
        for sep in '、，？！：… —':
            report = ear.inspect(self.take,f'春风{sep}吹过。',{},[WORDS[0],(sep,.6,.6),WORDS[1]])
            self.assertTrue(report['aligned'])
            self.assertEqual(report['gaps'][0]['kind'],'punctuation')
            self.assertNotIn('split',codes(report))

    def test_directed_pause_protects_only_named_boundary(self):
        take = np.concatenate([self.take,quiet(),voiced()])
        report = ear.inspect(take, '风吹小溪，阳光洒落。', dict(instruction='「风吹」后停半拍，其他地方不要停。'),
                             [('风吹',0,.6),('小溪',.9,1.2),('阳光',1.2,1.5),('洒落',1.8,2.4)])
        self.assertEqual([g['kind'] for g in report['gaps']],['directed','split'])
        self.assertEqual(len(ear.repair(take,report)[1]),1)
        report = ear.inspect(self.take,TEXT,dict(instruction='不要停顿。'),WORDS)
        self.assertIn('split',codes(report))

    def test_quiet_breath_above_cut_threshold_is_retained(self):
        # RMS 49 is quiet compared to the surrounding voice, but may be a breath.
        take = self.take.copy()
        take[14400:21600] = voiced(300,gain=70)
        report = ear.inspect(take,TEXT,{},WORDS)
        self.assertEqual(report['findings'][0]['level'],'retake')
        self.assertEqual(ear.repair(take,report)[1],[])

    def test_original_clock_and_isolated_peaks(self):
        take = np.concatenate([self.take, quiet(), voiced(hz=215)])
        take[18000] = 1000
        report = ear.inspect(take,'春风吹过门槛。',{},WORDS+[('门槛',1.8,2.4)])
        after, removed = ear.repair(take,report)
        [(a,b),(c,d)] = removed
        self.assertTrue(0<a<b<c<d<len(take))
        self.assertTrue(np.array_equal(after,np.r_[take[:a],take[b:c],take[d:]]))
        self.assertEqual(int(np.count_nonzero(after==1000)),int(np.count_nonzero(take==1000)))

    def test_stale_record_rejected(self):
        report = ear.inspect(self.take,TEXT,{},WORDS)
        with self.assertRaises(ValueError):
            ear.repair(voiced(1500),report)
        report['findings'][0]['cut'] = [2300,3500]
        with self.assertRaises(ValueError):
            ear.repair(self.take,report)

    def test_long_pause_at_punctuation_for_review_only(self):
        take = np.r_[quiet(900),voiced(),quiet(1000),voiced(hz=265),quiet(950)]
        report = ear.inspect(take,'这边。那里。',{},[('这边',.9,1.5),('那里',2.5,3.1)])
        self.assertEqual(len(report['gaps']),1)
        self.assertIn('pause',codes(report))
        self.assertEqual(ear.score(report),0)

    def test_explicit_intent_required_for_rise(self):
        tone = np.r_[voiced(1030,235),voiced(220,175)]
        expected = '最后一句轻轻上扬'
        for note in ('轻声问','不要上扬','别把尾音抬高',expected):
            report = ear.inspect(tone,'还有吗？',dict(instruction=note))
            self.assertEqual('rise' in codes(report),note==expected)
        self.assertEqual(report['findings'][0]['level'],'retake')
        rising = np.r_[voiced(1030,180),voiced(220,235)]
        report = ear.inspect(rising,'还有吗？',dict(instruction=expected))
        self.assertNotIn('rise',codes(report))

    def test_soft_ending_compares_to_same_speaker(self):
        direction = dict(instruction='渐弱，最后几个字慢慢收住。')
        for gain,alert in ((1200,False),(8000,True)):
            for gap in (0,300):
                tone = np.r_[voiced(),quiet(gap),voiced(hz=220,gain=gain)]
                report = ear.inspect(tone,'慢一点，轻一点。',direction)
                self.assertEqual('soft' in codes(report),alert)
                self.assertNotIn('soft', codes(ear.inspect(tone,'慢一点，轻一点。',{})))

    def test_hazards_and_flat_tone(self):
        self.assertIn('quiet',codes(ear.inspect(quiet(),'来吧。',{})))
        self.assertIn('quiet',codes(ear.inspect(np.full(24000,600,dtype='<i2'),'来吧。',{})))
        self.assertIn('rush',codes(ear.inspect(voiced(700),'这是一句说得非常快的句子。',{})))
        self.assertIn('flat',codes(ear.inspect(voiced(2300),'每天都是一样的。',{})))
        self.assertIn('peak',codes(ear.inspect(np.full(3000,-32768,dtype='<i2'),'你好。',{})))
        with self.assertRaises(ValueError):
            ear.inspect(np.zeros((2,30),dtype='<i2'),'你好。',{})
        with self.assertRaises(ValueError):
            ear.inspect(voiced().astype(np.float32),'你好。',{})

    def test_equal_gaps_are_not_auto_repaired(self):
        take = np.r_[self.take,quiet(),self.take]
        report = ear.inspect(take,'一个，两个，三个，四个。',{})
        self.assertIn('meter',codes(report))
        self.assertEqual(ear.repair(take,report)[1],[])

    def test_alignment_drift_caps_edit_and_retains_residual_issue(self):
        take = np.r_[voiced(),quiet(460),voiced(hz=260)]
        words = [('春风',0,.45),('吹过',.87,1.66)]
        report = ear.inspect(take,TEXT,{},words)
        output, [(a,b)] = ear.repair(take,report)
        self.assertGreater(a, .60*ear.RATE)
        self.assertLess(b, .87*ear.RATE)
        delta = (b-a)/ear.RATE
        updated = ear.inspect(output,TEXT,{},[words[0],('吹过',.87-delta,1.66-delta)])
        self.assertIn('split',codes(updated))
        self.assertLess(ear.score(updated),ear.score(report))
