"""Composition remains a bounded, editable diagram after role and prop matching."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import components
import diagram
import director
import growth
import motion
import shelf
import stage
import visual


def ball(r=97, color='gold', **kw):
    return dict(op='circle', fill=color, r=r, **kw)


PARTS = [dict(use='球', label='正面'), dict(draw=[ball(80, 'mint')], label='背面')]
SYMBOLS = {'球': [ball()]}


def compile_stage(spec, q='两个物件', symbols=SYMBOLS):
    draw, report = stage.compose(spec, q, symbols)
    s = diagram.expand(dict(scenes=[dict(draw=draw, bg='#000000')], symbols=symbols))['scenes'][0]
    return s, report


class StageTest(unittest.TestCase):
    def test_auto_pick_and_readable_positions(self):
        cases = [('并排比较', 'compare', 3), ('两个物件一起亮相', 'ensemble', 4),
                 ('上下两排比较', 'stack', 2), ('先后依次变成', 'chain', 4),
                 ('局部放大', 'focus', 4)]
        for q, layout, count in cases:
            p = dict(parts=(PARTS*2)[:count], heading='看一看')
            original = deepcopy(p)
            scene, result = compile_stage(p, q)
            self.assertEqual(p, original)
            self.assertEqual(result['layout'], layout)
            self.assertTrue(result['illustration'])
            self.assertEqual(len(result['parts']), count)
            for i, part in enumerate(result['parts']):
                node = scene['draw'][part['node']]
                self.assertEqual(motion.visible(node, 0), i == 0)
                self.assertTrue(motion.visible(node, .9))
                x, y = part['center']
                rx, ry = part['extent']
                self.assertTrue(100 <= x-rx <= x+rx <= 1820)
                self.assertTrue(250 <= y-ry <= y+ry <= 815)
            arrows = [n for n in scene['draw'] if n['op'] == 'arrow']
            self.assertEqual(len(arrows), count-1 if layout == 'chain' else 0)
            for n in arrows:
                self.assertEqual(n['motion']['type'], 'trace')
                self.assertGreater(n['points'][1][0], n['points'][0][0])
            self.assertIsNotNone(diagram.render(scene, 2, .78).getbbox())

    def test_actual_ink_fits_while_moving(self):
        # Includes an orbit in a scaled inset plus a combined rotation,
        # translation and pulse. Check real pixels, not just declared centres.
        art = [ball(22, x=170, y=-20, motion=dict(type='orbit', center=[15, 0], degrees=-350)),
               dict(op='rect', x=17, h=100, w=300, spin=180, dx=-55, grow=1.75)]
        item = dict(draw=art, motion=dict(type='keys', frames=[[0, 0, -50],
                    [.25, 70, 20, 1.5, 120], [1, 25, 65, 1]]))
        spec = dict(layout='compare', parts=[item, dict(use='球', motion=dict(type='pulse'))])
        scene, report = compile_stage(spec)
        for part in report['parts']:
            x, y, r, b = part['box']
            one = dict(scene, draw=[scene['draw'][part['node']]])
            for i in range(17):
                left, top, right, bottom = diagram.render(one, 1, i/16).getbbox()
                self.assertTrue(x <= left <= right <= r and y <= top <= bottom <= b)

    def test_scale_and_spot(self):
        p = dict(parts=PARTS, same_scale=True, spot=[5, -7])
        scene, info = compile_stage(p)
        first, second = info['parts']
        self.assertEqual(first['scale'], second['scale'])
        self.assertEqual(info['layout'], 'focus')
        self.assertEqual(first['spot'], [round(c+v*first['scale']) for c, v in zip(first['center'], p['spot'])])
        self.assertTrue(any(n['op'] == 'line' for n in scene['draw']))
        self.assertEqual(scene['draw'][first['node']]['children'], SYMBOLS['球'])

    def test_component_side_and_originality(self):
        text = dict(draw=[dict(op='text', text='一个字')])
        for key, comp in components.CATALOG.items():
            item = dict(component=key, params=deepcopy(comp['example']))
            s, report = compile_stage(dict(parts=[text, item]))
            self.assertEqual(report['layout'], 'focus')
            self.assertEqual(report['illustration'], 'picture' in item['params'])
            self.assertGreater(report['parts'][1]['scale'], .25)
            diagram.render(s, 1, .75)
        left = dict(component='question', params=dict(heading='看图', picture=[dict(op='use', name='球')]))
        s, report = compile_stage(dict(parts=[left, text]), '比较')
        self.assertTrue(report['illustration'])
        self.assertEqual(report['layout'], 'compare')

    def test_stage_contract_and_budget(self):
        deep = dict(op='use', name='球')
        for _ in range(6):
            deep = dict(op='group', children=[deep])
        for bad in [
            [], {}, {'parts': PARTS, 'file': 'a'}, {'parts': PARTS*3},
            {'parts': PARTS, 'spot': [4000, 4000]}, dict(parts=PARTS, spot=[True, 0]),
            dict(parts=PARTS, layout='stack', spot=[0, 0]), dict(parts=PARTS*2, layout='stack'),
            dict(parts=PARTS, layout=[]), dict(parts=PARTS, same_scale=1),
            dict(parts=PARTS, front=''), dict(parts=PARTS, back=[ball(x=0, y=0)]*320),
            dict(parts=PARTS, heading='两行\n文字'),
            *[dict(parts=[PARTS[1], p]) for p in [
                dict(use='空'), dict(use='球', draw=[ball()]), dict(use='球', label=''),
                dict(use='球', at=.2, until=.2), dict(draw=[deep]), dict(draw=[]),
                dict(use='球', motion=dict(type='trace')), dict(use='球', action='飞'),
                dict(use='球', motion={'type':'slide','from':[0,3000]}),
                dict(component='ratio', params={}), dict(draw=[ball()]*200+[ball()]*120),
            ]]
        ]:
            with self.assertRaises(ValueError):
                stage.compose(bad, '同框', SYMBOLS)
        with self.assertRaisesRegex(ValueError, '循环引用'):
            stage.compose(dict(parts=PARTS), '并排', {'球': [dict(op='use', name='球')]})

    def test_retrieval_and_link(self):
        p = json.loads((ROOT/'examples/kite-first.json').read_text(encoding='utf-8'))
        name = '信使'
        saved = shelf.make('燕尾风筝', [], p.pop('symbols')[name], '1'*64)
        p['library'][name] = dict(query='燕尾风筝')
        p['orchestration'] = True
        p['scenes'][0].update(visual=dict(query='前后对照'), stage=dict(parts=[
            dict(use=name), dict(draw=[ball()], motion=dict(type='pop', cue=[1, 1]))]))
        raw = json.dumps(p)
        session = growth.Session()
        with patch.object(shelf, 'read', return_value=([saved], [])):
            locked = director.unpack(raw, memory=session)
        self.assertTrue(session.rows[name]['matched'])
        self.assertEqual(locked['symbols'][name], saved['nodes'])
        compiled, rows = visual.design(locked)
        self.assertEqual(rows[0]['pick'], 'stage')
        self.assertEqual(rows[1]['follow_candidates'], [name])
        self.assertEqual(compiled['scenes'][0]['draw'][0]['op'], 'use')
        self.assertEqual(diagram.expand(locked), diagram.expand(compiled))
        self.assertEqual(json.dumps(p), raw)


if __name__ == '__main__':
    unittest.main()
