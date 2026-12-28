"""No network or external assets. Render a mix of static and animated symbols."""
from base64 import b64decode, b64encode
import copy
import hashlib
from io import BytesIO
from pathlib import Path
import re
import sys
import tempfile
import unittest

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import collection_view as view


def objects():
    return [
        dict(name='双圆',tags=['圆形','几何'],id='4'*64,origin='a'*64,nodes=[
            dict(op='circle',x=-90,r=78,fill='mint',dy=38),
            dict(op='circle',x=90,r=78,fill='coral',dy=-38)]),
        dict(name='深色长方形',tags=[],id='5'*64,origin='b'*64,nodes=[
            dict(op='group',x=-300,children=[
                dict(op='rect',w=914,h=380,fill='ink'),
                dict(op='circle',r=100,fill='gold')])]),
    ]


class GalleryTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'打开组件库.html'

    def test_gallery(self):
        records=objects()
        saved=copy.deepcopy(records)
        self.assertEqual(view.gallery(records,self.path), self.path)
        self.assertEqual(saved,records)
        doc=self.path.read_text(encoding='utf-8')
        self.assertEqual(doc.count('<article>'),2)
        self.assertIn('圆形 · 几何',doc)
        self.assertIn('a'*64,doc)
        self.assertIn('914 × 380',re.findall(r'画面约 (.*?) 像素',doc))
        self.assertEqual(doc.count('data-anim='),1)
        self.assertNotIn('https://',doc)
        self.assertNotIn('file://',doc)
        script=re.search(r'<script>(.*?)</script>',doc,re.S)[1]
        self.assertIn('sha256-'+b64encode(hashlib.sha256(script.encode()).digest()).decode(),doc)
        encoded=re.findall(r'data:image/\w+;base64,([^"]+)',doc)
        self.assertEqual(len(encoded),3)
        for data in encoded:
            with Image.open(BytesIO(b64decode(data))) as im:
                self.assertEqual(im.size,view.TILE)
                rgb=im.convert('RGB')
                diff=ImageChops.difference(rgb,Image.new('RGB',im.size,rgb.getpixel((0,0))))
                l,t,r,b=diff.getbbox()
                self.assertGreater(min(l,t,im.width-r,im.height-b),0)
        with Image.open(BytesIO(b64decode(encoded[1]))) as anim:
            self.assertGreater(anim.n_frames,1)

    def test_briefly_visible_child(self):
        record=objects()[0]
        record['nodes']=[dict(op='group',at=.19,off=.22,children=[
            dict(op='circle',r=20,at=.21,off=.31)])]
        _,animation,w,h=view._asset(record)
        self.assertEqual((w,h),(40,40))
        self.assertTrue(animation)

    def test_private_input_not_markup(self):
        r=objects()[0]
        r.update(name='</h2><script>alert(1)</script>',tags=['<img src=x>'])
        view.gallery([r],self.path)
        doc=self.path.read_text(encoding='utf-8')
        self.assertEqual(doc.count('<script>'),1)
        self.assertNotIn('<img src=x>',doc)
        self.assertIn('&lt;script&gt;',doc)
        self.assertNotIn('children',doc)

    def test_empty_and_atomic_update(self):
        view.gallery([],self.path)
        old=self.path.read_bytes()
        self.assertNotIn(b'<article>',old)
        bad=objects()
        bad[1]['nodes']=[dict(op='text',x=50,y=50,text='私有文字')]
        with self.assertRaises(ValueError):
            view.gallery(bad,self.path)
        self.assertEqual(self.path.read_bytes(),old)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_sheet(self):
        rows=[(r,action,'1 / 4') for r,action in zip(objects(),['新增','复用'])]
        jpg=self.path.with_suffix('.jpg')
        self.assertEqual(view.sheet(rows,jpg),jpg)
        with Image.open(jpg) as im:
            self.assertEqual(im.format,'JPEG')
            self.assertGreaterEqual(im.width,800)
            im.verify()
        view.sheet(rows*6,jpg)
        with Image.open(jpg) as im:
            self.assertGreater(im.height,1200)
        with self.assertRaises(ValueError):
            view.sheet(rows*7,jpg)
        view.sheet([],jpg)
        self.assertGreater(jpg.stat().st_size,200)
