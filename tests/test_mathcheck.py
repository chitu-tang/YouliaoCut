import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mathcheck


def project(expression='10-5+1', spoken='六'):
    return {'scenes': [{'text': f'共读了{spoken}页。'}],
            'math_checks': [{'scene': 1, 'expression': expression, 'template': '共读了{n}页。'}]}


class MathCheckTest(unittest.TestCase):
    def test_candles_and_synchronized_error(self):
        source = json.loads((ROOT / 'examples/candles.json').read_text(encoding='utf-8'))
        original = copy.deepcopy(source)
        self.assertIn('= 3', mathcheck.check(source)[0])
        self.assertEqual(source, original)
        scene = source['scenes'][7]
        scene['text'] = scene['text'].replace('三小时', '四小时')
        scene['captions'] = [line.replace('三小时', '四小时') for line in scene['captions']]
        with self.assertRaisesRegex(ValueError, '第 8 镜复算结果为 三'):
            mathcheck.check(source)

    def test_exact_arithmetic(self):
        for expr, words in [('5+3*4', '十七'), ('(5+3)*4', '三十二'),
                            ('(0.1+0.2)/0.3', '一'), ('(1/3+1/6)×2', '1'),
                            ('3−6÷2', '零'), ('2-5', '负三'), ('-3+(-4)', '-7'),
                            ('8/4', '两'), ('4*500', '两千'), ('10+0', '十'),
                            ('201*5', '一千零五'), ('1+10010', '一万零一十一'),
                            ('100000000+1000', '一亿零一千'), ('100010000+1', '一亿零一万零一'),
                            ('900000000000+1', '九千亿零一')]:
            with self.subTest(expr=expr):
                self.assertEqual(len(mathcheck.check(project(expr, words))), 1)

    def test_invalid_expressions(self):
        for expr in [None, [], '   ', '6', '3**2', '12//2', '6 + 0.0000001',
                     '1+999999999999', '1+1234567890123', '1/2', '3 / (1-1)',
                     '3+foo()', "1+__import__('os')", '2+4)', '2(3)', '1+2=3',
                     '1+', '1e2+1', '0x40+6', '3 + (3', '2 2+4', '6%100',
                     '1+' * 50 + '1', '0+' * 100 + '6', '('*15 + '2+4' + ')'*15,
                     '99999999999*' * 5 + '0+6']:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                mathcheck.check(project(expr))

    def test_bad_answer_or_slot(self):
        for spoken in ['五', '五六', '六十', '十六', '六页，再减一', '', '６']:
            with self.subTest(spoken=spoken), self.assertRaises(ValueError):
                mathcheck.check(project(spoken=spoken))
        for pattern in ['共读了六页。', '共读了{n}{n}页。', '{n}页。', '{n}', '{n}页{}', None]:
            data = project()
            data['math_checks'][0]['template'] = pattern
            with self.subTest(pattern=pattern), self.assertRaises(ValueError):
                mathcheck.check(data)

    def test_missing_and_malformed(self):
        self.assertEqual(mathcheck.check({'scenes': []}), [])
        for idx in [0, 2, True, -1, 1.0, '1']:
            data = project()
            data['math_checks'][0]['scene'] = idx
            with self.assertRaises(ValueError):
                mathcheck.check(data)
        for checks in [None, False, {}, [], [None], [{}], project()['math_checks'] * 51]:
            data = project()
            data['math_checks'] = checks
            with self.assertRaises(ValueError):
                mathcheck.check(data)


if __name__ == '__main__':
    unittest.main()
