"""Safe growth, canonical identity and no-clobber behaviour in a throwaway library."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shelf


def picture(r=68):
    return [dict(op='group', x=8, dy=-10, children=[
        dict(op='circle', r=r, fill='gold', spin=90),
        dict(op='curve', points=[[-34,8], [-25,29], [23,29], [35,8]], stroke='ink')
    ])]


def record(r=68):
    return shelf.make('笑脸', ['微笑', '笑脸图案'], picture(r), 'a'*64)


class ShelfTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'试用 我的组件库'
        context = patch.object(shelf, 'ROOT', self.root)
        context.start()
        self.addCleanup(context.stop)

    def test_isolated_roundtrip(self):
        self.assertEqual(shelf.read(), ([], []))
        self.assertEqual(shelf.add([]), ([], []))
        self.assertFalse(self.root.exists())
        d = record()
        self.assertEqual(shelf.add([d]), ([d['id']], []))
        self.assertEqual(shelf.read(), ([d], []))
        self.assertEqual(shelf.read(self.root.parent/'另一个目录'), ([], []))
        self.assertEqual([f.name for f in self.root.iterdir()], [d['id']+'.json'])
        self.assertEqual(set(d), {'id','nodes','origin','name','tags'})
        (self.root/'打开组件库.html').write_text('<p>预览</p>',encoding='utf-8')
        self.assertEqual(shelf.read(), ([d], []))
        data = json.dumps(d['nodes'], ensure_ascii=False, sort_keys=True, separators=(',',':'))
        self.assertEqual(sha256(data.encode()).hexdigest(), d['id'])
        self.assertLess(shelf.radius(d['nodes']), 128)

    def test_fingerprint_is_nodes_only(self):
        a = record()
        nodes = [dict(reversed(list(picture()[0].items())))]
        b = shelf.make('表情', [], nodes, 'b'*64)
        self.assertEqual(a['id'], b['id'])
        self.assertNotEqual(record(75)['id'], b['id'])
        nodes[0]['x'] = 9999
        self.assertEqual(b['nodes'], a['nodes'])
        self.assertEqual(shelf.add([a,b]), ([a['id']], []))
        self.assertEqual(shelf.add([b]), ([], []))
        self.assertEqual(shelf.read(), ([a], []))

    def test_data_only(self):
        for label in ['../名字', '稿件\n全文', 'https://a.b', '电话1234567', '甲'*25, '', None, 'a@b.com']:
            with self.subTest(label=label),self.assertRaises(ValueError):
                shelf.check_labels(label, [])
        for tags in [['a']*13,'一串文字',['../录音'],['py()']]:
            with self.assertRaises(ValueError):
                shelf.check_labels('小鸟',tags)
        with self.assertRaises(ValueError):
            shelf.make('月亮', [], picture(), 'file:///example.mov')
        for part in [dict(op='text',text='标签'), dict(op='tag',text='邮箱'),dict(op='use',name='他人作品'),
                     dict(op='image', url='remote'), dict(op='circle',r=6,script='some code'),
                     dict(op='circle',r=True),dict(op='circle',r=float('nan')),dict(op='group',children=[]),
                     dict(op='rect',w=60,h=40,x=893,dx=123),
                     dict(op='circle', r=50,scale=3,grow=4),dict(op='ellipse',w=3000,h=2)]:
            with self.subTest(op=part['op']), self.assertRaises(ValueError):
                shelf.make('小图', [], [dict(op='group',children=[part])], 'c'*64)
        extra = dict(record(),channel='私人栏目')
        invalid = [extra, dict(record(),id='0'*64), None]
        added, problems = shelf.add(invalid)
        self.assertEqual((added,len(problems)), ([],len(invalid)))
        self.assertFalse(self.root.exists())

    def test_shape_budgets(self):
        dot = dict(op='circle',r=10)
        for nodes in ([], [dot]*151, [dict(op='line',points=[[0,0],[1,1]])]*7000):
            with self.assertRaises(ValueError):
                shelf.fingerprint(nodes)
        chain = [dot]
        for _ in range(3):
            chain=[dict(op='group',children=chain)]
        self.assertEqual(len(shelf.fingerprint(chain)),64)
        with self.assertRaises(ValueError):
            shelf.fingerprint([dict(op='group', children=chain)])
        with patch.object(shelf,'MAX_BYTES',64),self.assertRaises(ValueError):
            record()

    def test_damaged_entries_do_not_poison_others(self):
        good,bad = record(),record(99)
        shelf.add([good,bad])
        file=self.root/(bad['id']+'.json')
        for encoded in [b'null',b'{}',b'\xff',b'{'*3000,b' '*shelf.MAX_BYTES+b'2',
                        json.dumps(good).encode(),
                        json.dumps(dict(bad,nodes=picture(45))).encode(),
                        ('{"name":"extra",'+json.dumps(bad)[1:]).encode()]:
            file.write_bytes(encoded)
            items,warnings=shelf.read()
            self.assertEqual(items,[good])
            self.assertTrue(warnings)
            self.assertNotIn(str(self.root),''.join(warnings))
            fresh,warnings=shelf.add([bad])
            self.assertFalse(fresh)
            self.assertTrue(warnings)
            self.assertEqual(file.read_bytes(),encoded)

    def test_ignore_symlinks(self):
        outside = self.root.parent/'other'
        outside.mkdir()
        d = record()
        try:
            self.root.symlink_to(outside,target_is_directory=True)
        except OSError as exc:
            self.skipTest(f'平台不支持普通用户创建链接 {exc}')
        self.assertTrue(shelf.read()[1])
        self.assertTrue(shelf.add([d])[1])
        self.assertEqual(list(outside.iterdir()),[])
        self.root.unlink()
        self.root.mkdir()
        file = outside/'copy.json'
        file.write_text(json.dumps(d))
        (self.root/(d['id']+'.json')).symlink_to(file)
        self.assertEqual(shelf.read()[0],[])
        self.assertTrue(shelf.add([d])[1])
        self.assertEqual(file.read_text(),json.dumps(d))

    def test_bounded_collection(self):
        first, second = record(), record(55)
        with patch.object(shelf, 'MAX_ITEMS', 1):
            self.assertEqual(shelf.add([first]),([first['id']],[]))
            self.assertTrue(shelf.add([second])[1])
            self.assertEqual(shelf.read(),([first],[]))

    def test_interrupted_write_leaves_no_record(self):
        with patch('shelf.os.fsync', side_effect=OSError()):
            added, warnings = shelf.add([record()])
        self.assertFalse(added)
        self.assertTrue(warnings)
        self.assertEqual(list(self.root.iterdir()),[])
        self.assertEqual(shelf.read(),([],[]))

    def test_concurrent_no_clobber(self):
        entries=[dict(record(),origin=f'{i:064x}') for i in range(24)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            runs=list(pool.map(lambda d: shelf.add([d]),entries))
        self.assertEqual(sum(len(result[0]) for result in runs),1)
        self.assertFalse(any(w for _,w in runs))
        winner=next(item for item,(ids,_) in zip(entries,runs) if ids)
        self.assertEqual(shelf.read(),([winner],[]))
        self.assertEqual(len(list(self.root.iterdir())),1)


if __name__ == '__main__':
    unittest.main()
