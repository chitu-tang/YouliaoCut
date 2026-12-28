"""Contract between the visual selector, the component library and the painter."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

from PIL import ImageChops, ImageColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import art
import components
import diagram


class ComponentsTest(unittest.TestCase):
    def test_catalog_previews_have_motion_and_leave_room_for_captions(self):
        self.assertGreaterEqual(len(components.CATALOG),10)
        for key, spec in components.CATALOG.items():
            with self.subTest(component=key):
                params = deepcopy(spec['example'])
                nodes = components.draw(key,params)
                self.assertEqual(params,spec['example'])
                self.assertEqual(nodes,json.loads(json.dumps(nodes,allow_nan=False)))
                scene = dict(draw=nodes,bg='#000000')
                images = [diagram.render(scene,0,p) for p in (0,.19,.38,.61,1)]
                for frame in images:
                    self.assertIsNotNone(frame.getbbox())
                    self.assertLessEqual(frame.getbbox()[3],855)
                    self.assertGreater(frame.getbbox()[1],122)
                self.assertIsNotNone(ImageChops.difference(images[0],images[-1]).getbbox())

    def test_minimal_parameters(self):
        for key,spec in components.CATALOG.items():
            with self.subTest(component=key):
                p = {k:spec['example'][k] for k in spec['required']}
                diagram.validate(dict(draw=components.draw(key,p)))
                for k in spec['required']:
                    with self.assertRaises(ValueError):
                        components.draw(key,{a:v for a,v in p.items() if a!=k})

    def test_percentage_sector_and_label_agree(self):
        for v in [0,12.5,35.29,50,99.999,100]:
            with self.subTest(percent=v):
                nodes = components.draw('ratio',dict(heading='当前占比',percent=v))
                ring = nodes[0]['children']
                labels = [n['text'] for n in ring if n['op']=='text']
                self.assertEqual(labels,[str(v)+'%'])
                arcs = [n for n in ring if n['op']=='arc']
                if not v:
                    self.assertFalse(arcs)
                else:
                    self.assertEqual(len(arcs),1)
                    self.assertAlmostEqual(arcs[0]['end']-arcs[0]['start'],3.6*v)
                im = diagram.render(dict(draw=nodes),1,1)
                for i in range(100):
                    rad = math.radians(-90+3.6*(i+.5))
                    point = round(492+213*math.cos(rad)),round(467+213*math.sin(rad))
                    if abs(i+.5-v)>.2:
                        self.assertEqual(im.getpixel(point)==ImageColor.getrgb(art.MINT),i+.5<v)

    def test_custom_picture_slots(self):
        symbols = {'圆点':[dict(op='circle',r=32,fill='#FF0077')]}
        slots = [dict(op='use',name='圆点')]
        for key, points in [('question',[(1390,465)]), ('compare',[(553,441),(1367,441)]),
                            ('study',[(503,491)]),('zoom',[(559,450)]),('ending',[(960,348)])]:
            with self.subTest(component=key):
                p = deepcopy(components.CATALOG[key]['example'])
                if key=='compare':
                    p.update(left=slots,right=slots)
                else:
                    p['picture'] = slots
                scene = dict(draw=components.draw(key,p))
                expanded = diagram.expand(dict(symbols=symbols,scenes=[scene]))
                im = diagram.render(expanded['scenes'][0],1,1)
                for point in points:
                    self.assertEqual(im.getpixel(point),(255,0,119))

    def test_invalid_data(self):
        fail = [('unknown', {}),('ending',False),('study', {'sub':'没写出处'}),
                ('zoom',{'picture':[]}),('steps',{'items':['一']}),
                ('compare',{'pair':['一','二','三']}),('dialogue',{'pair':['一',' ']}),
                ('ending',{'heading':'a'*21}),('ending',{'sub':'换\n行'}),
                ('ending',{'banner':'浮标'})]
        fail += [('ratio',{'percent':v}) for v in ('5%',-1,101,False,1.00001,float('nan'))]
        for key,p in fail:
            with self.subTest(component=key,params=p), self.assertRaises(ValueError):
                components.draw(key,dict({'heading':'试一试'},**p) if isinstance(p,dict) else p)
        for node in [dict(op='file',path='x'),dict(op='text',text='π'),dict(op='circle',r=-7)]:
            scene = dict(draw=components.draw('zoom',dict(heading='检查',picture=[node])))
            with self.assertRaises(ValueError):
                diagram.validate(scene)


if __name__=='__main__':
    unittest.main()
