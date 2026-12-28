"""Two independent drafts. Tests must never touch the user's working collection."""
from pathlib import Path
import contextlib
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import diagram
import director
import growth
import shelf
import studio
import tts_local


def sample():
    raw=json.loads((ROOT/'examples/visual.json').read_text(encoding='utf-8'))
    raw['library']={'船':dict(query='纸船',tags=['折纸小船'])}
    return raw


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def load(raw, session):
    return director.unpack(json.dumps(raw,ensure_ascii=False),memory=session)


class GrowthTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        patcher=patch.object(shelf,'ROOT',self.root/'测试库')
        patcher.start()
        self.addCleanup(patcher.stop)

    def seed(self):
        d=sample()
        rec=shelf.make('纸船',['折纸小船'],d['symbols']['船'],'a'*64)
        added,warnings=shelf.add([rec])
        self.assertEqual(added,[rec['id']])
        self.assertFalse(warnings)
        return rec

    def preview(self,d):
        mem=growth.Session()
        data=load(d,mem)
        with contextlib.redirect_stdout(io.StringIO()):
            out=studio.build('测试',data,self.root/'preview',mode='silent',preview=True,memory=mem)
        return read(out/'library.json')

    def test_empty_and_frozen(self):
        d=sample()
        with self.assertRaisesRegex(ValueError,'没有唯一'):
            load(dict(d,symbols={}),growth.Session())
        rec=self.seed()
        d['symbols'].clear()
        mem=growth.Session()
        saved=load(d,mem)
        self.assertEqual(saved['symbols']['船'],rec['nodes'])
        self.assertNotIn('library',saved)
        self.assertEqual(d['symbols'],{})
        with patch.object(shelf,'read',side_effect=AssertionError('不能查库')):
            self.assertEqual(load(saved,growth.Session()),saved)
            self.assertNotIn('library',load(sample(),growth.Session(enabled=False)))
            self.assertEqual(diagram.expand(saved),diagram.expand(director.unpack(json.dumps(saved))))

    def test_check_preview_and_refresh(self):
        d=sample()
        spec=self.root/'d.json'
        spec.write_text(json.dumps(d),encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(studio.main(['--check','--plan',str(spec)]),0)
            self.assertEqual(studio.main(['--library']),0)
        log=self.preview(d)
        self.assertFalse(shelf.ROOT.exists())
        self.assertEqual(log['summary']['added'],0)
        self.assertEqual(log['items'][0]['status'],'pending')
        self.assertEqual([s['shot'] for s in log['items'][0]['shots']],[1,2,4])
        self.seed()
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(studio.main(['--find','折纸小船']),0)
            self.assertEqual(studio.main(['--refresh-library']),0)
        self.assertIn('自动匹配 纸船',out.getvalue())
        self.assertTrue((shelf.ROOT/growth.CATALOG).is_file())

    def test_failure_never_learns(self):
        mem=growth.Session()
        d=load(sample(),mem)
        with patch.object(studio,'verify',side_effect=RuntimeError('成片复核失败')), \
             patch.object(studio.cut,'render_segment',side_effect=RuntimeError('中断渲染')), \
             contextlib.redirect_stdout(io.StringIO()),self.assertRaises(RuntimeError):
            studio.build('未完成',d,self.root/'bad',mode='silent',height=720,memory=mem)
        self.assertFalse(shelf.ROOT.exists())
        self.assertFalse((self.root/'bad').exists())

    def test_nested_opt_in_and_timeline(self):
        d=sample()
        d['symbols']['叶子']=d['symbols']['船']
        d['symbols']['船']=[dict(op='use',name='折纸')]
        d['symbols']['折纸']=[dict(op='use',name='叶子')]
        d['library']['折纸']={}
        # Include a simple chain without extra wrappers to stay in the six-level drawing budget.
        for i in (0,3):d['scenes'][i]['visual']['params']['picture']=[dict(op='circle',r=20)]
        log=self.preview(d)
        self.assertEqual([r['status'] for r in log['items']],['skipped','skipped'])

    def test_hidden_and_unreferenced(self):
        d=sample()
        d['symbols']['风筝']=[dict(op='circle',r=50)]
        d['symbols']['灯笼']=[dict(op='circle',r=60)]
        d['symbols']['空船']=[dict(op='circle',r=70)]
        d['library'].update({'风筝':{},'灯笼':{},'空船':{}})
        d['scenes'][1]['draw'][0:0]=[dict(op='use',name='风筝',x=960,y=526),
            dict(op='use',name='空船',x=2980,y=500)]
        log=self.preview(d)
        self.assertEqual([r['status'] for r in log['items']],['pending','miss','miss','miss'])

    def test_new_and_same_name_conflict(self):
        rec=self.seed()
        d=sample()
        d['symbols']['船']=[dict(op='circle',r=100)]
        original=load(d,growth.Session())
        self.assertEqual(original['symbols']['船'],rec['nodes'])
        d['library']['船']['mode']='new'
        self.assertEqual(load(d,growth.Session())['symbols'],d['symbols'])
        shelf.add([shelf.make('纸船',[],d['symbols']['船'],'b'*64)])
        d['library']['船']['mode']='auto'
        self.assertEqual(load(d,growth.Session())['symbols'],d['symbols'])
        for bad in ({'id':rec['id']},{'url':'https://example.org'},{'query':'../abc'},{'tags':['a/b']},{'mode':'random'}):
            d['library']['船']=bad
            with self.assertRaises(ValueError):load(d,growth.Session())

    def test_invalid_draw_is_never_silently_imported(self):
        d=sample()
        d['symbols']['船']+=[dict(op='text',text='测试')]
        self.assertEqual(self.preview(d)['items'][0]['status'],'skipped')

    def test_assembly_fallback_and_short_motion(self):
        d=sample()
        parts=[dict(op='circle',r=88)]
        for _ in range(3):parts=[dict(op='group',children=parts)]
        shelf.add([shelf.make('纸船',[],parts,'e'*64)])
        mem=growth.Session()
        resolved=load(d,mem)
        self.assertEqual(resolved['symbols'],d['symbols'])
        self.assertTrue(mem.rows['船']['incompatible'])
        d['scenes'][1]['draw'][-1].update(at=.30,off=.50,until=.48)
        details=self.preview(d)
        self.assertIn(2,[x['shot'] for x in details['items'][0]['shots']])

    def test_two_verified_exports(self):
        if not (tts_local.DIRECTORY/tts_local.MODEL).is_file():self.skipTest('未安装本地音色')
        d=sample()
        d['scenes']=d['scenes'][:3]
        for s,ch in zip(d['scenes'],'甲乙丙'):s['text']=ch+'。'
        def run(i):
            src=self.root/f'{i}.json'
            src.write_text(json.dumps(d),encoding='utf-8')
            folder=self.root/f'out{i}'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(studio.main(['测试','--plan',str(src),'-o',str(folder),'--height','720','--mode','local']),0)
            self.assertTrue((folder/'画面核验.jpg').is_file())
            return read(folder/'library.json')
        added=run(1)
        self.assertEqual(added['summary']['added'],1)
        d['symbols'].clear()
        d['library']['船']=dict(query='折纸小船')
        d['scenes'][1]['draw'][-1]['dx']=400
        reused=run(2)
        self.assertEqual(reused['summary'],dict(before=1,after=1,reused=1,added=0,reuse_shots=[1,2]))
        self.assertFalse(reused['items'][0]['fallback'])
        self.assertEqual(added['film'],reused['items'][0]['origin'])
        self.assertGreater(reused['items'][0]['shots'][0]['changed_pixels'],200)
        self.assertEqual(added['items'][0]['id'],reused['items'][0]['id'])
        self.assertEqual(len(shelf.read()[0]),1)
