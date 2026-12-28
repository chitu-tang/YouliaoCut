"""Synthetic evidence only. No network, no claim that a URL was read."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import director
import editorial
import studio


def sample():
    def entry(key):
        return dict(id=key, publisher='测试机构'+key, title='测试数据', published='2024',
                    accessed='2025-01-01', method='read', url='https://'+key.lower()+'.mockdata.org/report',
                    locator='测试段落', scope='虚拟数据', limit='不可外推', quote='测试样本'+key+'为 27% 的演示记录')
    x = json.loads((ROOT/'examples/diagram.json').read_text(encoding='utf-8'))
    del x['math_checks'], x['sources']
    x['editorial'].update(mode='research', queries=['数据口径', '样本局限'], evidence=[entry('A'), entry('B')])
    for i, s in enumerate(x['scenes']):
        s.pop('captions',None)
        s.update(role='fact' if i<2 else 'view', text='测试样本中有百分之二十七。' if i<2 else '这个例子不能推广。')
        if i < 2:
            s['basis']=dict(line=s['text'], refs=['AB'[i]], why='仅指示例，测试用')
    return x


class EditorialTests(unittest.TestCase):
    def test_report_is_complete(self):
        obj=sample()
        with patch('socket.getaddrinfo',side_effect=AssertionError('unexpected network')):
            d=director.unpack(json.dumps(obj))
            report=editorial.check(d)
            text, sources=editorial.report(d, report)
        self.assertEqual(report['facts'], [1,2])
        self.assertEqual(report['read'], ['A','B'])
        self.assertEqual(len(sources),2)
        self.assertIn('测试机构A', text)
        self.assertIn('不可外推', text)
        self.assertIn('第 2 镜', sources[1])

    def test_block_unfounded_trend_in_title_and_draw(self):
        d=sample()
        d['title']='为什么越来越常见'
        with self.assertRaisesRegex(ValueError,'趋势'):
            editorial.check(d)
        d['editorial']['comparison']=dict(before='2020年2人',after='2021年3人',metric='同口径样本',refs=['A','B'])
        editorial.check(d)
        d=sample()
        d['scenes'][0]['draw'].append(dict(op='tag',text='逐年增多'))
        with self.assertRaisesRegex(ValueError,'趋势'):
            editorial.check(d)

    def test_no_legacy_implicit_or_partial_metadata(self):
        d=sample()
        d.pop('editorial')
        with self.assertRaises(ValueError):
            director.unpack(json.dumps(d), legacy=True)
        for s in d['scenes']:
            s.pop('basis',None)
            s.pop('role')
        with self.assertRaises(ValueError):
            director.unpack(json.dumps(d))
        self.assertEqual(director.unpack(json.dumps(d),legacy=True)['title'], d['title'])

    def test_require_evidence(self):
        for field in ('premise','discarded','counterpoint','angle','audience','voice','evidence','queries'):
            d=sample()
            d['editorial'].pop(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                editorial.check(d)
        for field in ('publisher','quote','url','id'):
            d=sample()
            a,b=d['editorial']['evidence']
            a[field]=b[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                editorial.check(d)

    def test_edited_claim_or_unlinked_source(self):
        d=sample()
        d['scenes'][0]['text']='另一种说法。'
        with self.assertRaisesRegex(ValueError,'basis.line'):
            editorial.check(d)
        for refs in ([], ['X'], ['B']):
            d=sample()
            d['scenes'][0]['basis']['refs']=refs
            with self.assertRaises(ValueError):
                editorial.check(d)
        d=sample()
        d['scenes'][2]['text']='调查显示这是常态。'
        with self.assertRaisesRegex(ValueError,'统计'):
            editorial.check(d)

    def test_percent_binding(self):
        d=sample()
        s=d['scenes'][0]
        s['text']=s['basis']['line']='占百分之二十八。'
        with self.assertRaisesRegex(ValueError,'百分比'):
            editorial.check(d)
        self.assertEqual(editorial.percentages('百分之七十九，百分之十，百分之三点五和1.2％。'),{79,10,3.5,1.2})
        d=sample()
        d['scenes'][0]['draw'].append(dict(op='text',text='28%'))
        with self.assertRaisesRegex(ValueError,'百分比'):
            editorial.check(d)

    def test_reject_tracking_copy_and_fake_trend(self):
        d=sample()
        a,b=d['editorial']['evidence']
        b['url']=a['url']+'?utm_source=copy'
        with self.assertRaisesRegex(ValueError,'重复'):
            editorial.check(d)
        d=sample()
        d['title']='为何逐年增加'
        d['editorial']['comparison']=dict(before='前',after='后',metric='人数',refs=['A'])
        with self.assertRaisesRegex(ValueError,'四位年份'):
            editorial.check(d)

    def test_subtitle_numerical_punctuation(self):
        for wrong in ('为75%。','为7.5。','为-7.5%。'):
            d=sample()
            d['editorial']['evidence'][0]['quote']='The first demonstration had 7.5 percent of total.'
            s=d['scenes'][0]
            s['text']=s['basis']['line']='为7.5%。'
            s['captions']=['为7.5%']
            director.unpack(json.dumps(d))
            s['captions']=[wrong]
            with self.assertRaisesRegex(ValueError,'字幕与旁白不符'):
                director.unpack(json.dumps(d))

    def test_receipt(self):
        d=sample()
        src=d['editorial']['evidence'][0]
        src['method']='match'
        r=src['receipt']=dict(url=src['url'],quote=src['quote'],final_url=src['url'],sha256='a'*64,accessed=src['accessed'])
        self.assertEqual(editorial.check(d)['matched'],['A'])
        r['snapshot']=True
        with self.assertRaises(ValueError):
            editorial.check(d)
        src['method']='snapshot'
        self.assertEqual(editorial.check(d)['snapshots'],['A'])
        r['quote']='被替换的短语'
        with self.assertRaises(ValueError):
            editorial.check(d)

    def test_no_web_claim_from_single_model(self):
        with patch.object(director,'ollama',return_value=json.dumps(sample())):
            with self.assertRaisesRegex(RuntimeError,'核读原文'):
                director.direct('测试','ollama','m')

    def test_wrong_math_fails_before_render(self):
        d=json.loads((ROOT/'examples/candles.json').read_text(encoding='utf-8'))
        s=d['scenes'][7]
        s['text']=s['text'].replace('三小时','四小时')
        s['captions']=[c.replace('三小时','四小时') for c in s['captions']]
        with tempfile.TemporaryDirectory() as tmp, patch.object(studio,'build',side_effect=AssertionError('rendered')):
            f=Path(tmp)/'bad.json'
            f.write_text(json.dumps(d),encoding='utf-8')
            errors=io.StringIO()
            with redirect_stderr(errors),redirect_stdout(io.StringIO()):
                self.assertEqual(studio.main(['--quick','--plan',str(f)]),1)
            self.assertIn('第 8 镜复算结果为 三',errors.getvalue())
            d.pop('math_checks')
            with self.assertRaisesRegex(ValueError,'math_checks'):
                director.unpack(json.dumps(d))
