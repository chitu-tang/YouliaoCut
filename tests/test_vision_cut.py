"""Shot selection against synthetic 8 Hz observations. No models, media or TTS."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mix
from vision_cut import Director, _window


def observations():
    # A highly relevant first second, a hard cut, then a longer usable shot.
    frames = [dict(time=i/8, quality=.8, sharpness=.8, flash=False,
                   focus=[.5,.5], motion=.1) for i in range(32)]
    return dict(duration=4., start=0., end=4., rate=8, frames=frames,
                segments=[dict(start=0., end=1.), dict(start=1., end=4.)])


class Windows(unittest.TestCase):
    def setUp(self):
        self.scan = observations()
        self.scores = np.full(32, .32)

    def test_never_straddles_cut_or_moves_a_pinned_start(self):
        self.assertIsNone(_window(self.scan,self.scores,3.1,'auto',[]))
        self.assertIsNone(_window(self.scan,self.scores,.5,'auto',[],fixed=.75))
        w = _window(self.scan,self.scores,3.,'auto',[])
        self.assertEqual((w['start'],w['out'],w['segment']), (1.,4.,2))

    def test_avoids_repeating_the_same_range(self):
        first = _window(self.scan,self.scores,1.,'auto',[])
        used = [(first['start'], first['out'])]
        second = _window(self.scan,self.scores,1.,'auto',used)
        self.assertEqual(second['overlap'], 0.)
        self.assertTrue(second['start'] >= first['out'] or second['out'] <= first['start'])

    def test_impact_uses_early_local_peak_not_late_motion(self):
        self.scan['frames'][10]['motion'] = .75
        self.scan['frames'][22]['motion'] = .95
        w = _window(self.scan,self.scores,2.,'impact',[],fixed=1.)
        self.assertEqual(w['peak'], 1.25)
        self.scan['frames'][12]['flash'] = True
        self.assertIsNone(_window(self.scan,self.scores,2.,'impact',[],fixed=1.))


class Selection(unittest.TestCase):
    def setUp(self):
        self.asset = dict(kind='footage', name='橘猫.mp4', title='橘猫', tags=['橘猫'],
                          sha256='a'*64, width=1920, height=1080, focus=[.5,.5],
                          duration=4., start=0., warnings=[])
        self.pool = [(80,self.asset,['橘猫'])]
        self.scan = observations()
        self.scores = np.full((32,1), .32)
        self.scores[:8] = .45
        self.director = Director(model=object())
        self.director.root = ROOT
        self.director.queries = ['橘猫']
        self.director.analysis[self.asset['sha256']] = (self.scan,self.scores,np.full(32,.2))
        inspect = patch('media_render.inspect_asset',return_value=dict(warnings=[]))
        inspect.start()
        self.addCleanup(inspect.stop)

    def test_generic_similarity_rejected_despite_matching_filename(self):
        self.scores[:] = .201
        self.assertFalse(self.director.compare(self.pool,{}, {},'橘猫','footage',1.,None))
        self.scores[:] = .36
        self.assertTrue(self.director.compare(self.pool,{}, {},'橘猫','footage',1.,None))

    def test_action_cannot_use_frozen_video_even_with_high_visual_score(self):
        q = '橘猫抬爪'
        self.director.queries = [q]
        self.asset['tags'].append('抬爪')
        for part in ({'query':q}, {'query':q,'action':'抬爪'}):
            with self.subTest(part=part):
                for movement in (.3,0.):
                    for frame in self.scan['frames']:
                        frame['motion'] = movement
                    matches = self.director.compare(self.pool,{'text':q},part,q,'footage',1.,None)
                    self.assertEqual(bool(matches), movement>0)

    def test_motion_is_required_per_window_not_per_file(self):
        for frame in self.scan['frames'][:8]:
            frame['motion']=0.
        choices=self.director.compare(self.pool,{},dict(action='抬爪'),'橘猫','footage',.75,None)
        self.assertGreaterEqual(choices[0][3]['start'],1.)

    def test_subject_precedes_unrelated_motion(self):
        second=dict(self.asset,name='雨滴.mp4',sha256='b'*64)
        calm=deepcopy(self.scan)
        for f in self.scan['frames']:
            f['motion']=1.
        self.scores[:]=.38
        self.director.analysis[second['sha256']]=(calm,np.full((32,1),.43),np.full(32,.2))
        choices=self.director.compare(self.pool+[(0,second,[])],{},dict(moment='impact'),'橘猫','footage',1.,None)
        self.assertEqual(choices[0][1]['sha256'],second['sha256'])

    def conform(self, durations, required=False):
        # Preflight precedes TTS. The actual audio starts one second into the film.
        d = self.director
        original = dict(number=1,kind='daily',text='橘猫',transition_frames=0)
        d.original = [deepcopy(original)]
        scene = dict(original,kind='material',clips=[])
        lines = []
        t = 1.
        for cue,seconds in enumerate(durations,1):
            part = dict(query='橘猫',cue=cue,required=required)
            candidates = d.preflight(1,original,part,'橘猫','footage',self.pool,None)
            asset = candidates[0][1]
            self.assertLess(asset['start'],1.)
            scene['clips'].append(mix.clip_for(original,part,'橘猫',asset))
            lines.append(dict(text='橘猫',start=t,end=t+seconds))
            t += seconds
        tm = dict(start_frame=24,end_frame=round(t*24),speech_end=t)
        mix.sync(scene,tm,lines,24)
        scenes = [scene]
        d.conform(scenes,[tm],[lines],24,ROOT)
        return scenes[0]

    def test_measured_duration_forces_another_shot(self):
        scene = self.conform([2.5])
        clip = scene['clips'][0]
        self.assertEqual((clip['first'],clip['last']), (24,84))
        chosen = self.director.decisions[1,1]['chosen']
        self.assertEqual(chosen['segment'], 2)
        self.assertEqual(clip['start'], chosen['start'])
        self.assertAlmostEqual(chosen['out']-chosen['start'],2.5)

    def test_optional_second_part_too_long_restores_whole_scene(self):
        scene = self.conform([.75,3.25])
        self.assertEqual(scene['kind'],'daily')
        self.assertNotIn('clips',scene)
        self.assertIn(1,self.director.fallbacks)
        self.assertFalse(self.director.decisions)
        self.assertFalse(any(self.director.history.values()))

    def test_required_material_cannot_silently_fall_back(self):
        with self.assertRaises(ValueError):
            self.conform([3.25],required=True)


if __name__ == '__main__':
    unittest.main()
