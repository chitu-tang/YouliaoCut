"""Old plans remain stable. Verify real layers, cues, cuts and symbol reuse."""
from pathlib import Path
from copy import deepcopy
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import ImageChops
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

import bridge
import cut
import director
import diagram
import growth
import motion
import shelf
import studio
import tts_local
import visual


def sample():
    return json.loads((ROOT/'examples/flight.json').read_text(encoding='utf-8'))


def scenes():
    prop=dict(op='use',name='球',x=340,y=410)
    data=dict(visual_design=True,orchestration=True,
              symbols={'球':[dict(op='circle',r=65,fill='#FF3300')]},
              scenes=[dict(visual=dict(query='同一只球'),draw=[dict(prop,x=x)],bg='#000000',text='球')
                      for x in (340,1580)])
    return data


def resolve(d):
    items=diagram.expand(d)['scenes']
    bridge.resolve(items,[dict(start_frame=i*72,end_frame=i*72+72) for i in range(len(items))],24)
    return items


class Orchestration(unittest.TestCase):
    def test_old_and_manual(self):
        d=scenes()
        del d['orchestration']
        self.assertNotIn('bridge',resolve(d)[1])
        d['orchestration']=True
        d['scenes'][1]['transition']={'type':'wipe'}
        self.assertEqual(resolve(d)[1]['transition']['type'],'wipe')
        d=scenes()
        d['scenes'][1]['visual']['follow']=False
        self.assertNotIn('bridge',resolve(d)[1])
        d['scenes'][1]['visual']['follow']='不存在'
        with self.assertRaises(ValueError):resolve(d)

    def test_single_clean_object_and_exact_landing(self):
        old,new=resolve(scenes())
        count=new['transition_frames']
        self.assertEqual(new['transition']['type'],'carry')
        prev=340
        for i in range(count):
            frame=bridge.instant(old,new,i,71,24,71)
            x,y,r,b=frame.split()[0].getbbox()
            self.assertEqual(r-x,131)
            self.assertGreaterEqual(x+65,prev)
            self.assertEqual((y,b),(345,476))
            prev=x+65
        self.assertEqual(prev,1580)
        self.assertFalse(ImageChops.difference(frame,diagram.render(new,i/24,i/71)).getbbox())

    def test_nested_orientation_and_rejections(self):
        d=scenes()
        s=d['scenes'][1]
        s['draw']=[dict(op='group',x=1210,y=260,turn=90,scale=1.5,
                        children=[dict(op='use',name='球',x=100,y=120)])]
        z=resolve(d)[1]['bridge']['arrival']
        self.assertAlmostEqual(z[0],1030)
        self.assertAlmostEqual(z[1],410)
        self.assertEqual(z[2:],[1.5,90,False])
        for extra in [dict(at=.34),dict(flip=True),dict(x=2200),dict(x=340),dict(scale=.08)]:
            d=scenes()
            d['scenes'][1]['draw'][0].update(extra)
            self.assertNotIn('bridge',resolve(d)[1])
        d=scenes()
        d['scenes'][1]['draw'].append(dict(op='rect',x=1580,y=420,w=240,h=240,fill='ink'))
        self.assertNotIn('bridge',resolve(d)[1])
        d=scenes()
        d['scenes'][0]['draw']*=2
        self.assertNotIn('bridge',resolve(d)[1])

    def test_attached_marker_no_double_image(self):
        d=scenes()
        mark=dict(op='group',children=[dict(op='circle',r=18,fill='#0000FF'),
                                       dict(op='circle',r=4,fill='#33CCFF')])
        d['scenes'][0]['draw'].append(dict(mark,x=340,y=410,motion=dict(type='pop')))
        d['scenes'][1]['draw'].append(dict(op='group',x=1540,y=410,children=[dict(mark,x=40)]))
        old,cur=resolve(d)
        self.assertEqual(len(cur['bridge']['companions']),1)
        for i in range(cur['transition_frames']):
            im=bridge.instant(old,cur,i,71,24,71)
            x,y,r,b=im.split()[2].getbbox()
            self.assertEqual((r-x,b-y),(37,37))
        d['scenes'][0]['draw'].append(dict(mark,x=60,y=200))
        self.assertEqual(resolve(d)[1]['bridge']['companions'],[])

    def test_do_not_join_hidden_or_changed_detail(self):
        d=scenes()
        m=dict(op='group',x=300,y=620,children=[dict(op='circle',r=22),dict(op='circle',r=11)])
        d['scenes'][0]['draw'].append(m)
        for other in (dict(m,x=1230,off=.01),dict(m,x=1000,flip=True),
                      dict(m,x=1040,children=[dict(op='circle',r=35),dict(op='circle',r=11)])):
            d['scenes'][1]['draw'][1:]=[other]
            self.assertEqual(resolve(d)[1]['bridge']['companions'],[])

    def test_no_overlapping_annotations(self):
        d=scenes()
        for s,name,x in zip(d['scenes'],['前一个标题','后一个标题'],[270,1350]):
            s['draw']+=[dict(op='text',x=x,y=130,text=name,size=64),
                        dict(op='circle',x=x,y=760,r=24,fill='#777777')]
        old,new=resolve(d)
        present=set()
        for i in range(new['transition_frames']):
            im=bridge.instant(old,new,i,71,24,71)
            for y in (130,760):
                a=bool(im.crop((60,y-50,500,y+50)).getbbox())
                b=bool(im.crop((1110,y-50,1610,y+50)).getbbox())
                self.assertFalse(a and b)
                present.add((a,b))
        self.assertEqual(present,{(True,False),(False,False),(False,True)})

    def test_static_set_and_nested_subject_survive(self):
        d=scenes()
        for s in d['scenes']:
            prop=s['draw'][0]
            s['draw']=[dict(op='rect',x=925,y=130,w=90,h=80,fill='#00FF00'),
                       dict(op='group',x=20,y=30,children=[prop])]
        old,new=resolve(d)
        for i in range(new['transition_frames']):
            im=bridge.instant(old,new,i,71,24,71)
            self.assertEqual(im.getpixel((925,130)),(0,255,0))
            self.assertEqual(im.split()[0].getbbox()[1::2],(375,506))

    def test_originality_and_collisions(self):
        d=sample()
        self.assertEqual(director.unpack(json.dumps(d)),sample())
        d['scenes'][0]['draw']=[]
        with self.assertRaises(ValueError):director.unpack(json.dumps(d))
        d=sample()
        d['scenes'][0]['stage']['parts']=[{'draw':[dict(op='text',text='好')]}]*2
        d['scenes'][2]['stage']=deepcopy(d['scenes'][0]['stage'])
        for s in d['scenes']:s['visual'].pop('follow',None)
        with self.assertRaisesRegex(ValueError,'至少两镜'):director.unpack(json.dumps(d))
        d=sample()
        d['orchestration']=False
        with self.assertRaises(ValueError):director.unpack(json.dumps(d))

    def test_real_composition_and_timing(self):
        if not (tts_local.DIRECTORY/tts_local.MODEL).is_file():self.skipTest('未安装普通话音色')
        read=lambda f:json.loads(f.read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as path,patch.object(shelf,'ROOT',Path(path)/'物件'):
            d=sample()
            d['library']={'飞机':dict(query='纸飞机')}
            out=Path(path)/'movie'
            memory=growth.Session()
            locked=director.unpack(json.dumps(d),memory=memory)
            studio.build('测试',locked,out,mode='local',height=720,memory=memory)
            stats=read(out/'check.json')['orchestration']
            self.assertEqual((stats['compositions'],stats['bridges']),(2,2))
            self.assertGreaterEqual(stats['timed'],4)
            self.assertTrue((out/'节拍核验.jpg').exists())
            self.assertEqual(len(read(out/'library.json')['items'][0]['shots']),3)
            tl=read(out/'build/timeline.json')
            scene=tl['scenes'][1]
            act=scene['draw'][-1]
            start=scene['timing']['start_frame']
            dur=scene['timing']['end_frame']-start-1
            self.assertAlmostEqual(motion.window(act)[0]*dur+start,scene['cues'][1]['start']*24)
            self.assertNotIn('window',d['scenes'][1]['draw'][-1]['motion'])
            self.assertNotIn('window',read(out/'project.json')['scenes'][1]['draw'][-1]['motion'])
            self.assertEqual(read(out/'orchestration.json')['summary'],stats)
            # A different target must change the carry even if the old shot is cached.
            plan=read(out/'project.json')
            plan['scenes'][1]['draw'][-1]['x']+=25
            (out/'retry.json').write_text(json.dumps(plan),encoding='utf-8')
            again=cut.run(out/'retry.json',out/'build',mode='local',height=720)
            self.assertNotEqual(again['scenes'][1]['bridge']['arrival'],scene['bridge']['arrival'])
