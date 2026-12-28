"""Offline checks for custom drawings and their limits."""
from pathlib import Path
import json
import sys
import unittest
from PIL import ImageColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import art
import diagram


class DiagramTest(unittest.TestCase):
    def test_examples(self):
        example = json.loads((ROOT/'examples/diagram.json').read_text(encoding='utf-8'))
        fragment = (ROOT/'DRAW.md').read_text(encoding='utf-8').split('```json')[1].split('```')[0]
        for data in [example, json.loads(fragment)]:
            for scene in diagram.expand(data)['scenes']:
                if scene['kind'] == 'diagram':
                    for p in (0, .36, .8, 1):
                        image = diagram.render(scene, p*6, p)
                        self.assertEqual((image.mode,image.size), ('RGB',(1920,1080)))

    def test_symbols_cover_and_motion(self):
        use = dict(op='use',name='圆',x=500,y=400,dx=400,ease='linear',at=.1,until=.9,off=1)
        data = dict(symbols={'圆':[dict(op='circle',r=20,fill='gold')]},
                    scenes=[dict(draw=[use],bg='#000000')],cover_draw=[use])
        expanded = diagram.expand(data)
        self.assertEqual(expanded['cover_draw'][0]['op'], 'group')
        self.assertEqual(diagram.expand(expanded), expanded)
        self.assertEqual(data['cover_draw'][0]['op'], 'use')
        for p,x in [(0,None),(.1,500),(.3,600),(.9,900),(.98,900),(1,None)]:
            im = diagram.render(expanded['scenes'][0],0,p)
            if x:
                self.assertEqual(im.getpixel((x,400)), ImageColor.getrgb(art.GOLD))
            else:
                self.assertIsNone(im.getbbox())

    def test_local_coordinates(self):
        scene = dict(bg='#000000',draw=[dict(op='group',x=500,y=500,turn=90,flip=True,
                     scale=2,children=[dict(op='circle',x=50,r=10,fill='white')])])
        im = diagram.render(scene,0,.5)
        self.assertEqual(im.getpixel((500,400)), (255,255,255))

    def test_shapes(self):
        items = [dict(op='sector',x=400,y=400,r=90,start=-30,end=150),
                 dict(op='arc',x=400,y=400,r=110,start=0,end=200),
                 dict(op='curve',points=[[260,300],[360,240],[400,300],[650,510]]),
                 dict(op='ellipse',w=140,h=30,x=400,y=600,spin=170),
                 dict(op='arrow',points=[[100,100],[150,150]],stroke='coral')]
        for obj in items:
            im = diagram.render(dict(draw=[obj],bg='#000000'),1,.7)
            self.assertIsNotNone(im.getbbox())

    def test_reject_invalid_shapes(self):
        for bad in [dict(op='circle',r=-1), dict(op='file',path='x'),
                    dict(op='tag',text='π'), dict(op='line',points=[[0,1]]),
                    dict(op='tag',text='题',size=True), dict(op='rect',w=1,h=float('nan')),
                    dict(op='group',children=[]), dict(op='circle',r=20,at=.5,until=.1),
                    dict(op='sector',r=4,start=0,end=450),dict(op='circle',r=2,fill='url(x)')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                diagram.validate(dict(draw=[dict(x=440,y=290,**bad)]))

    def test_bad_references(self):
        use = dict(op='use',name='a')
        for symbols in [{},{'a':[use]},{'a':[dict(op='use',name='b')],'b':[use]},
                        {'a':[dict(op='circle',r=100)]*161}]:
            with self.assertRaises(ValueError):
                diagram.expand(dict(symbols=symbols,cover_draw=[use]*2))


if __name__ == '__main__':
    unittest.main()
