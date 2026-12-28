from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

import diagram
import review_visual as visual


def label(text='标记', x=950, y=330, **kwargs):
    return dict(op='text', text=text, x=x, y=y, **kwargs)


def fixture(*nodes, **kwargs):
    scene = dict(number=1, kind='diagram', draw=list(nodes), bg='#142039',
                 timing=dict(start_frame=54, end_frame=175), cues=[])
    scene.update(kwargs)
    diagram.validate(scene)
    return dict(fps=24, scenes=[scene])


class VisualReview(unittest.TestCase):
    def inspect(self, data):
        copy = deepcopy(data)
        found = visual.inspect(data,None)
        self.assertEqual(copy,data)
        self.assertEqual(found,json.loads(json.dumps(found,allow_nan=False)))
        self.assertEqual(len(set(i['key'] for i in found)),len(found))
        self.assertTrue(all(54<=i['frame']<175 for i in found))
        return found

    def fixed(self, data, *expected):
        issues = self.inspect(data)
        self.assertEqual({i['code'] for i in issues},set(expected))
        self.assertTrue(all(i['fix'] and i['patch'] for i in issues))
        visual.repair(data,issues)
        diagram.validate(data['scenes'][0])
        self.assertFalse(self.inspect(data))
        return data['scenes'][0]['draw']

    def test_size_and_underlay(self):
        org = label(size=34,color='#192038')
        repaired, = self.fixed(fixture(org),'visual_small','visual_contrast')
        self.assertGreaterEqual(repaired['size'],40)
        self.assertIn('stroke',repaired)

    def test_tag_color_not_bg_color(self):
        dark = dict(label(),op='tag',fill='#161616',color='#171717')
        good = dict(label(x=340),op='tag',fill='gold')
        repaired,ok = self.fixed(fixture(dark,good),'visual_contrast')
        self.assertEqual(ok,good)
        self.assertEqual(repaired['color'],'white')

    def test_z_order_and_contrast(self):
        bg = dict(op='rect',x=950,y=330,w=240,h=68,fill='cream')
        self.fixed(fixture(label(),bg),'visual_hidden')
        self.fixed(fixture(bg,label()),'visual_contrast')
        self.assertFalse(self.inspect(fixture(bg,label(stroke='ink'))))

    def test_overlap_only_when_simultaneous(self):
        self.assertFalse(self.inspect(fixture(label(off=.5),label('替换',at=.5))))
        self.fixed(fixture(label(),label('稍后出现',at=.6)),'visual_overlap')
        self.assertFalse(self.inspect(fixture(label(),label('路过',y=480,motion={
            'type':'slide','from':[0,-150]},until=.5))))

    def test_caption_and_channel(self):
        one,two = self.fixed(fixture(label(x=150,y=90),label(y=930),
            channel='测试',cues=[dict(start=4,end=5,text='测试字幕')]),'visual_logo','visual_caption')
        self.assertGreater(one['y'],120)
        self.assertLess(two['y'],860)
        self.assertFalse(self.inspect(fixture(label(x=160,y=930),
            cues=[dict(start=4,end=5,text='居中')])))

    def test_rotated_and_mirrored_parent(self):
        parent = dict(op='group',x=1912,y=340,turn=90,flip=True,children=[label(x=0,y=0)])
        fixed, = self.fixed(fixture(parent),'visual_edge')
        self.assertEqual(fixed['x'],1912)
        self.assertGreater(fixed['children'][0]['y'],20)

    def test_protected_and_unrepairable_are_retained(self):
        parent = dict(op='group',x=700,y=340,children=[label(x=0,y=0,size=22)])
        d = fixture(parent,label(x=-400),protected=[[0]])
        issues = self.inspect(d)
        self.assertEqual(len(issues),2)
        self.assertTrue(all(not i['fix'] for i in issues))
        backup = deepcopy(d)
        visual.repair(d,issues)
        self.assertEqual(backup,d)

    def test_transitions_and_non_diagram_excluded(self):
        caption = label(size=30,off=.1)
        d = fixture(caption,transition_frames=18)
        self.assertFalse(self.inspect(d))
        d['scenes'][0]['kind']='image'
        d['scenes'][0]['transition_frames']=0
        self.assertFalse(self.inspect(d))

    def test_multiple_samples_reserve_space(self):
        d = fixture(label(size=32,x=210),label(size=32,x=280))
        results = self.inspect(d)
        self.assertTrue(any(not result['fix'] for result in results))
        visual.repair(d,results)
        self.assertTrue(all(item['code']=='visual_small' for item in self.inspect(d)))

    def test_no_balloon_or_relaxing_template_width(self):
        moving = fixture(label(size=20,grow=5))
        narrow = fixture(label(text='一个很窄的标签', size=50, maxw=80))
        for d in (moving,narrow):
            problems = self.inspect(d)
            self.assertEqual(len(problems),1)
            self.assertEqual(problems[0]['code'],'visual_small')
            self.assertEqual(problems[0]['patch'],{})
