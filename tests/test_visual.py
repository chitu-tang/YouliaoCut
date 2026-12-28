"""Verify matching, drawing, transitions and evidence on the actual expanded plan."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import components
import diagram
import director
import studio
import visual


def story():
    return json.loads((ROOT/'examples/visual.json').read_text(encoding='utf-8'))


class VisualTest(unittest.TestCase):
    def test_same_words_different_picture(self):
        def choose(query):
            data=dict(scenes=[dict(text='下一句是什么？',visual=dict(
                query=query,params=dict(heading='一次旅行',pair=['明天出门','早点睡觉'])))])
            _,rows=visual.design(data)
            return rows[0]['pick']
        self.assertEqual(choose('两条气泡一问一答'),'dialogue')
        self.assertEqual(choose('两幅图并排左右对比'),'compare')
        self.assertEqual(choose('箭头演示前因和结果，变化轨迹'),'cause')

    def test_rank_and_diversity(self):
        for q,key in [('用扇形显示百分比','ratio'),('原话引语','quote'),
                      ('调查研究笔记','study'),('放大物体细节','zoom'),('步骤依次出现','steps')]:
            self.assertEqual(visual.rank(q)[0]['id'],key)
        a,b=({r['id']:r['score'] for r in visual.rank('两幅图并排对比',history=h)}
             for h in ([],['compare']))
        self.assertLess(b['compare'],a['compare'])
        self.assertEqual(a['dialogue'],b['dialogue'])

    def test_end_to_end_expansion(self):
        d=story()
        self.assertEqual(director.unpack(json.dumps(d)),d)
        planned,rows=visual.design(d)
        self.assertEqual([r['pick'] for r in rows],['question','original','steps','zoom','ending'])
        self.assertEqual(rows[3]['transition']['center'],[559,450])
        self.assertEqual(rows[3]['transition']['type'],'iris')
        self.assertEqual(d,story())
        self.assertEqual(diagram.expand(planned),diagram.expand(d))
        self.assertTrue(all(len(r['candidates'])>=3 for r in rows))
        self.assertEqual(diagram.expand(diagram.expand(d)),diagram.expand(d))

    def test_anchor_and_override(self):
        d=story()
        s=d['scenes'][1]
        s['visual']['anchor']=[1391,462]
        self.assertEqual(visual.design(d)[1][1]['transition']['type'],'cut')
        s['visual']['flow']='return'
        self.assertEqual(visual.design(d)[1][1]['transition']['type'],'push_right')
        s['transition']={'type':'wipe'}
        self.assertEqual(visual.design(d)[1][1]['transition']['type'],'wipe')

    def test_fail_closed(self):
        for mutate in [
            lambda s:s.pop('visual'),
            lambda s:s['visual'].update(pick='missing'),
            lambda s:s['visual'].update(pick='question'),
            lambda s:s['visual'].update(anchor=[1920,0]),
            lambda s:s['visual'].update(params={'heading':'标题','url':'file:///etc'}),
            lambda s:s['visual'].update(params={'heading':'占比','percent':-1}),
            lambda s:s['visual'].update(params={}),
            lambda s:s.update(draw=[{'op':'text'}]),
            lambda s:s.update(transition={'type':'iris'}),
            lambda s:s['visual']['params'].update(picture=[{'op':'use','name':'不存在'}]),
        ]:
            d=story()
            mutate(d['scenes'][0])
            with self.assertRaises(ValueError):
                director.unpack(json.dumps(d))

    def test_manual_pick_and_safeguards(self):
        d=story()
        v=d['scenes'][0]['visual']
        v.update(pick='zoom',reason='这一段要给船舱特写')
        self.assertEqual(visual.design(d)[1][0]['pick'],'zoom')
        del d['scenes'][1]
        for i in range(len(d['scenes'])):
            d['scenes'][i]['visual']=dict(query='纸飞机的收尾',pick='ending',
                reason='测试纯套用',params=dict(heading='纸飞机'))
        with self.assertRaisesRegex(ValueError,'至少两镜'):
            director.unpack(json.dumps(d))

    def test_stat_on_picture_needs_evidence(self):
        d=story()
        d['scenes'][2]['visual']=dict(query='占比圆环',params=dict(heading='进度',percent=26))
        with self.assertRaisesRegex(ValueError,'统计'):
            director.unpack(json.dumps(d))

    def test_preview_and_timeline(self):
        with tempfile.TemporaryDirectory() as folder:
            out=studio.build('小船',story(),Path(folder)/'preview',mode='silent',preview=True)
            for name in ['candidates.jpg','视觉手记.txt','motion.jpg','build/storyboard.jpg']:
                self.assertTrue((out/name).stat().st_size>200)
            raw=json.loads((out/'project.json').read_text(encoding='utf-8'))
            timeline=json.loads((out/'build/timeline.json').read_text(encoding='utf-8'))
            report=json.loads((out/'visual.json').read_text(encoding='utf-8'))
            self.assertEqual(report['summary']['auto'],4)
            for a,b,c in zip(raw['scenes'],timeline['scenes'],report['shots']):
                self.assertIn('visual',a)
                self.assertTrue(b['draw'])
                self.assertEqual(c['transition_frames'],b['transition_frames'])
                self.assertEqual(c['start_frame'],b['timing']['start_frame'])
                self.assertEqual(c['transition'],b['transition'])
