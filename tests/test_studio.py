"""Public test inputs only. The two provider tests do not send requests."""
from __future__ import annotations
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio, director, diagram, plan, tts_local


def story():
    return {'editorial':dict(mode='story',topic='一个窗户故事',question='有几扇窗',audience='儿童',
                              premise='故事为虚构',angle='观察次序',counterpoint='窗户可以并排出现',
                              discarded='去掉窗外风景',voice='轻松'),'title':'两扇窗','symbols':{'窗':[{'op':'rect','w':100,'h':120,'round':12,'fill':'mint'}]},
            'scenes':[{'role':'example','text':'打开一扇。','kind':'diagram','draw':[{'op':'use','name':'窗','x':600,'y':400,'dx':150}]},
                      {'role':'example','text':'再开一扇。','kind':'diagram','draw':[{'op':'use','name':'窗','x':900,'y':440}]},
                      {'role':'view','text':'一共有两扇。','kind':'stat','heading':'两扇窗'}]}


def dumped(data):return json.dumps(data,ensure_ascii=False)


class DirectorTest(unittest.TestCase):
    def test_symbols_roundtrip(self):
        obj=story()
        obj['cover_draw']=obj['scenes'][0]['draw']
        d=director.unpack('```json\n'+dumped(obj)+'\n```')
        self.assertEqual(d,obj)
        self.assertEqual(diagram.expand(d)['cover_draw'][0]['op'],'group')

    def test_reference(self):
        x=director.unpack((ROOT/'examples/diagram.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(x['scenes']),3)

    def test_no_media_or_empty_plans(self):
        for key,val in [('track','../a.wav'),('audio','file:a'),('video','test.mp4'),('image','https://example.org'),('pause',float('inf')),('captions',['改了口播']),('kind','image')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                obj=story()
                obj['scenes'][0][key]=val
                director.unpack(dumped(obj))
        for d in [[],{'title':'a'},dict(story(),track='some.wav'),dict(story(),scenes=[{'text':'照念'}]*3)]:
            with self.assertRaises(ValueError):director.unpack(dumped(d))

    def test_budget_and_glyphs(self):
        with self.assertRaises(ValueError):director.unpack('a'*(director.MAX_BYTES+1))
        with self.assertRaises(ValueError):director.unpack(dumped(dict(story(),title='🫡')))
        with self.assertRaises(RuntimeError):director.unpack('{"blocked":"没有公开依据"}')

    def test_provider_boundaries(self):
        with patch.object(director,'ollama',side_effect=['{}',dumped(story())]) as fake:
            data=director.direct('有几扇窗？','ollama','localdemo')
            self.assertEqual(data['title'],'两扇窗')
            self.assertEqual(fake.call_count,2)
        with patch.object(director,'codex',return_value='{}') as fake:
            with self.assertRaises(ValueError):director.direct('问题','codex',None)
            self.assertEqual(fake.call_count,1)
        with self.assertRaises(ValueError):director.ollama('问题','remote:cloud')
        with self.assertRaises(RuntimeError):director._LocalOnly().redirect_request()

    def test_no_implicit_network(self):
        with patch.dict(os.environ,{},clear=True),patch.object(director,'codex') as remote,patch.object(director,'ollama') as local:
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(studio.main(['一个想法']),1)
            remote.assert_not_called()
            local.assert_not_called()

    def test_cli_topic(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(director,'ollama',return_value=dumped(story())) as fake:
            source=Path(temp)/'one'
            with patch.object(studio,'build',return_value=source) as create:
                self.assertEqual(studio.main(['来个窗户小故事','--model','localdemo','--mode','local','-o',str(source)]),0)
                self.assertIn('来个窗户小故事',fake.call_args.args[0])
                self.assertIn('智能配音与声音设计',fake.call_args.args[0])
                self.assertEqual(create.call_args.args[1],dict(story(),dubbing={'mode':'auto'}))

    def test_cli_dub_switch(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'one'
            plan=Path(folder)/'input.json'
            plan.write_text(dumped(story()),encoding='utf-8')
            args=['同一稿','--plan',str(plan),'-o',str(source)]
            with patch.object(studio,'build',return_value=source) as create:
                for switches,expected in [([], story()),(['--dub','off'],dict(story(),dubbing={'mode':'off'})),
                                          (['--style','talk','--speaker','34'],
                                           dict(story(),dubbing=dict(mode='auto',style='talk',speaker=34)))]:
                    self.assertEqual(studio.main(args+switches),0)
                    self.assertEqual(create.call_args.args[1],expected)
                create.reset_mock()
                with contextlib.redirect_stderr(io.StringIO()):
                    for flags in [['--dub','off','--speaker','4'],['--dub','auto','--mode','say'],['--speaker','103']]:
                        self.assertEqual(studio.main(args+flags),1)
                create.assert_not_called()

    def test_existing_output(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileExistsError):studio.build('窗口',story(),Path(folder))

    def test_local_movie_if_installed(self):
        if not (tts_local.DIRECTORY/tts_local.MODEL).is_file():self.skipTest('未安装离线音色')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            draft=root/'输入.json'
            draft.write_text(dumped(story()),encoding='utf-8')
            with patch.object(director,'direct',side_effect=AssertionError('不得额外调用模型')):
                self.assertEqual(studio.main(['来个窗户小故事','--plan',str(draft),'--height','720','--mode','local','-o',str(root/'result')]),0)
            report=json.loads((root/'result/check.json').read_text(encoding='utf-8'))
            self.assertEqual(report['diagrams'],2)
            self.assertTrue(all(e['voice']=='local' for e in report['sound']))
            self.assertTrue((root/'result/motion.jpg').is_file())


if __name__=='__main__':unittest.main()
