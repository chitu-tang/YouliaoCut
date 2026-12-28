"""Object motion in parent coordinates, with and without caption timing."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import art
import diagram
import motion
import shelf


def disk(**fields):
    return dict(op='circle', x=100, y=200, r=10, fill='white', **fields)


def still(node, p, **kwargs):
    return diagram.render(dict(draw=[node], bg='#000000'), p*4, p, **kwargs)


class Actions(unittest.TestCase):
    def test_legacy_visibility_and_transform(self):
        old = disk(at=.25, until=.75, off=.9, dx=20, dy=-40, grow=3, spin=120, scale=2, turn=-4)
        for p, seen in [(0, False), (.25, True), (.89, True), (.9, False), (1, False)]:
            self.assertEqual(motion.visible(old, p), seen)
        self.assertEqual(motion.pose(old, 0), (100, 200, 2, -4))
        self.assertEqual(motion.pose(old, .5), (110, 180, 4, 56))
        self.assertEqual(motion.pose(old, 1), (120, 160, 6, 116))
        self.assertEqual(motion.pose(old, .375)[0], 100 + 20*art.ease(.25))

    def test_multiple_stops_relative_and_composed(self):
        keys = dict(type='keys', frames=[[0, 0, 0], [.25, 40, 20, 1.5, 90],
                                          [.75, 40, 20, 1.5, 90], [1, 100, 80, .5]])
        node = disk(motion=keys, scale=2, turn=5)
        diagram.validate(dict(draw=[node]))
        self.assertEqual(motion.pose(node, .25), (140, 220, 3, 95))
        self.assertEqual(motion.pose(node, .7), (140, 220, 3, 95))
        self.assertEqual(motion.pose(node, 1), (200, 280, 1, 5))
        self.assertEqual(motion.pose(node, .0625)[0], 100+40*art.ease(.25))
        self.assertEqual(motion.pose(dict(node, ease='linear'), .0625)[0], 110)
        old = dict(node, dx=50, dy=-50, grow=2, spin=180)
        self.assertEqual(motion.pose(old, .5), (165, 195, 4.5, 185))

    def test_orbit_and_local_reflection(self):
        orb = disk(ease='linear', motion={'type':'orbit', 'center':[50, 200], 'degrees':-180})
        for p, xy in [(0, (100, 200)), (.5, (50, 150)), (1, (0, 200))]:
            x, y, scale, angle = motion.pose(orb, p)
            self.assertAlmostEqual(x, xy[0])
            self.assertAlmostEqual(y, xy[1])
            self.assertEqual(angle, 0)
            self.assertEqual(scale, 1)
        parent = dict(op='group', children=[orb], flip=True, turn=90, x=900, y=400)
        self.assertEqual(still(parent, .5).getpixel((750, 350)), (255, 255, 255))

    def test_entry_and_emphasis(self):
        slide = disk(ease='linear', motion={'type':'slide', 'from':[100, -50]}, at=.2, until=.6)
        self.assertFalse(motion.visible(slide, .19))
        self.assertEqual(motion.pose(slide, .2)[:2], (200, 150))
        self.assertAlmostEqual(motion.pose(slide, .4)[0], 150)
        self.assertEqual(motion.pose(slide, .9)[:2], (100, 200))
        for kind, peak, scale in [('pop', .68, 1.08), ('pulse', .5, 1.16)]:
            node = disk(ease='linear', motion={'type':kind})
            self.assertAlmostEqual(motion.pose(node, peak)[2], scale)
            self.assertAlmostEqual(motion.pose(node, 1)[2], 1)

    def test_trace_uses_distance_and_moving_arrow(self):
        points = [0j, 0j, 20+0j, 20+80j]
        self.assertEqual(motion.trace(points, .5), [0j, 20+0j, 20+30j])
        self.assertEqual(motion.trace([0j, 0j], .5), [])
        arrow = dict(op='arrow', points=[[10,100], [210,100]], stroke='white', width=6,
                     motion={'type':'trace'}, ease='linear')
        self.assertIsNone(still(arrow, 0).getbbox())
        middle = still(arrow, .5)
        self.assertEqual(middle.getpixel((90, 107)), (255,255,255))
        self.assertEqual(middle.getpixel((176, 100)), (0,0,0))
        self.assertEqual(still(arrow, 1).getpixel((176, 100)), (255,255,255))
        for obj in [dict(op='line', points=[[20,60], [80,60], [180,60]]),
                    dict(op='curve', points=[[50,70], [100,8], [100,90], [190,90]]),
                    dict(op='arc', x=120, y=90, r=60, start=0, end=300)]:
            self.assertEqual(still(obj, 1).tobytes(),
                             still(dict(obj, motion={'type':'trace'}), 1).tobytes())

    def test_cue_estimate_then_bind_frozen_timing(self):
        use = dict(op='use', name='球', motion={'type':'slide', 'from':[300, 0],
                    'cue':[2, 3], 'part':[0, .5]}, ease='linear')
        data = dict(symbols={'球':[disk()]}, scenes=[dict(text='一二三', captions=['一','二','三'], draw=[use])])
        before = deepcopy(data)
        scene = diagram.expand(data)['scenes'][0]
        actor = scene['draw'][0]
        self.assertAlmostEqual(motion.window(actor)[0], 1/3)
        self.assertAlmostEqual(motion.window(actor)[1], 2/3)
        cues = [dict(start=10,end=10.4),dict(start=10.4,end=11),dict(start=11,end=13.6)]
        tm = dict(start_frame=240, end_frame=337)
        motion.bind(scene, tm, cues, 24)
        self.assertAlmostEqual(motion.window(actor)[0], .1)
        self.assertAlmostEqual(motion.window(actor)[1], .5)
        self.assertAlmostEqual(motion.pose(actor, .3)[0], 150)
        self.assertFalse(motion.visible(actor, .09))
        self.assertTrue(motion.visible(actor, .75))
        copy = json.loads(json.dumps(scene))
        motion.bind(copy, tm, cues, 24)
        self.assertEqual(copy, scene)
        self.assertEqual(data, before)
        self.assertNotIn('motion', actor['children'][0])
        self.assertEqual(shelf.fingerprint(actor['children']), shelf.fingerprint([disk()]))

    def test_example_binds_to_real_caption_marks(self):
        import cut
        import transitions
        source = (ROOT/'ACTIONS.md').read_text(encoding='utf-8')
        fragment = source.split('```json')[1].split('```')[0]
        draft = json.loads(fragment)
        draft.update(title='路径演示', track='example.wav')
        draft['scenes'][0].update(start=0, end=1.5, pause=0, marks=[0, .5], bg='#000000')
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            with wave.open(str(folder/'example.wav'), 'wb') as f:
                f.setparams((1, 2, 24000, 0, 'NONE', 'NONE'))
                f.writeframes(bytes(72000))
            path = folder/'draft.json'
            path.write_text(json.dumps(draft), encoding='utf-8')
            timeline = cut.run(path, folder/'build', height=720)
            scene = timeline['scenes'][0]
            # The speech mark is at .5s, one third into this 1.5s scene.
            shot = scene['draw']
            self.assertAlmostEqual(motion.window(shot[3])[1], 12/35)
            self.assertAlmostEqual(motion.window(shot[1])[0], 12/35)
            frames = transitions._decode(folder/'build/film.mp4', [1, 6, 12, 32])
            # Sample the ball along its arc and the line before/after it grows.
            self.assertGreater(frames[6].getpixel((240, 47))[0], 180)
            self.assertGreater(frames[12].getpixel((315, 122))[0], 180)
            self.assertLess(frames[12].getpixel((240, 122))[0], 30)
            self.assertGreater(frames[32].getpixel((240, 122))[0], 140)

    def test_visibility_before_cue(self):
        for kind in ('orbit','keys','pop','pulse','trace','slide'):
            node = dict(motion=dict(type=kind, cue=[2,2], window=[.25,.75]))
            self.assertEqual(motion.visible(node, 0), kind in ('orbit','keys','pulse'))
            self.assertTrue(motion.visible(node, 1))

    def test_world_pose_override_is_external(self):
        child = disk()
        item = dict(op='group', x=100, y=100, children=[child])
        self.assertEqual(still(item, .4).getpixel((200, 300)), (255,255,255))
        override = {id(child): (605+100j, 2+0j, False)}
        frame = still(item, .4, poses=override)
        self.assertEqual(frame.getpixel((200, 300)), (0,0,0))
        self.assertEqual(frame.getpixel((620, 100)), (255,255,255))
        with self.assertRaises(ValueError):
            still(dict(item, poses=override), .4)

    def test_timing_errors_and_storage(self):
        node = disk(motion=dict(type='pulse', cue=[1, 3]))
        with self.assertRaises(ValueError):
            diagram.expand(dict(scenes=[dict(text='一二', captions=['一','二'], draw=[node])]))
        with self.assertRaises(ValueError):
            motion.bind(dict(draw=[node]), dict(start_frame=240, end_frame=280),
                        [dict(start=0, end=.25)]*3, 24)
        with self.assertRaisesRegex(ValueError, 'motion'):
            shelf.fingerprint([dict(op='group', children=[node])])

    def test_validation_is_bounded(self):
        invalid = [None, [], 3, {}, dict(type=[]), dict(type='x'), dict(type='pop', code=''),
                   dict(type='trace'), dict(type='keys', frames=[[0,0,0]]),
                   dict(type='keys', frames=[[0,0,0]]*25), dict(type='keys', frames=[[0,0,0],[.5,0,0]]),
                   dict(type='keys', frames=[[0,0,0],[0,0,0],[1,1,2]]),
                   dict(type='keys', frames=[[0,0,0],[1,0,0,0]]),
                   dict(type='keys', frames=[[0,0,0],[1,0,0,1,0,0]]),
                   dict(type='keys', frames=[[0,0,0],True]), dict(type='keys', frames=[[0,0,0],[1,0,1e100]]),
                   dict(type='pop', cue=[0,1]), dict(type='pulse', cue=[1,True]),
                   dict(type='pulse', cue=[2,1]), dict(type='pop', part=[0,.3]),
                   dict(type='pop', cue=[1,1], part=[.6,.3]),
                   dict(type='pulse', cue=[1,1], window=[float('nan'),1]),
                   dict(type='orbit', center=[1,2], degrees=float('inf')),
                   dict(type='orbit', center=[1], degrees=90), {'type':'slide', 'from':[False,1]}]
        for spec in invalid:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                diagram.validate(dict(draw=[disk(motion=spec)]))
        for spec in [dict(type='pulse'), dict(type='pop'),
                     dict(type='keys',frames=[[0,0,0],[.5,0,0,2],[1,0,0]])]:
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, '8 倍'):
                diagram.validate(dict(draw=[dict(op='group', scale=2, motion=spec, children=[disk(scale=4)])]))


if __name__ == '__main__':
    unittest.main()
