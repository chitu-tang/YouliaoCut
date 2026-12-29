"""Offline selection desk, including untrusted local labels and preview-only cuts."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import vision_view


def fixture():
    seg = dict(start=4., end=14., peak=8., moment=.2)
    record = dict(id='abc', name='池塘.mp4', kind='footage', start=4., end=14.,
                  truncated=True, sampled=80, encoded=20, segments=[seg],
                  related=[dict(query='池塘水滴', similarity=.333),
                           dict(query='水面倒影', similarity=.28),
                           dict(query='天上月亮', similarity=.1)])
    still = dict(id='def', name='月亮.jpg', kind='photo', start=0., end=0.,
                 sampled=1, encoded=1, segments=[],related=[dict(query='天上月亮',similarity=.35)])
    chosen = dict(id='abc', name='池塘.mp4', points=37.1, mean=.333, relative=.07,
                  quality=.6, activity=.1, start=7.5, out=9., peak=8., segment=1, moment='active',
                  thumb='vision/abc-01.jpg')
    other = dict(chosen, id='def', name='月亮.jpg', mean=.23, points=26., start=0.,
                 out=None, peak=None, moment='still', activity=0., thumb=None)
    first = dict(shot=1, cue=1, first=0, last=36, query='池塘里的水滴', chosen=chosen,
                 options=[chosen,other], reasons=['动作幅度与口播相符'], rejected_short=['雨滴.mov'])
    second = dict(shot=1, cue=3, first=36, last=96, query='月亮', chosen=other,
                  options=[other], reasons=['视觉区分度较低，请复看'])
    data = dict(vision=dict(model='测试模型', inventory=[record,still], decisions=[first,second],
                            issues=[dict(name='不可用的画面',reason='解码失败')]))
    info = dict(title='雨和月亮',fps=24,scenes=[dict(text='雨又落下了，月亮呢？',
                cues=[dict(start=0.,text='雨'),dict(start=.7,text='又落下了'),dict(start=1.49,text='月亮呢')])])
    return data,info


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        (self.folder/'vision').mkdir()
        (self.folder/'vision/abc-01.jpg').write_bytes(b'thumbnail')
        self.report,self.info = fixture()

    def render(self, preview=False):
        self.stats = vision_view.write(self.folder,self.report,self.info,preview)
        return (self.folder/'选镜台.html').read_text(encoding='utf-8')

    def test_real_timeline_and_alternatives(self):
        original = deepcopy(self.report)
        html = self.render()
        self.assertEqual(self.report,original)
        self.assertEqual(json.loads((self.folder/'vision.json').read_text(encoding='utf-8')),original['vision'])
        self.assertEqual(self.stats,dict(assets=2, sampled=81, encoded=21, decisions=2, uncertain=1, issues=1))
        for token in ('雨和月亮','测试模型','<video','build/film.mp4','雨，又落下了','<h2>月亮呢</h2>',
                      '7.50 – 9.00 秒','运动峰值 8.000 秒','left:35.0000%;width:15.0000%',
                      'class="peak" style="left:40.0000%', 'data-play="1.50000000"',
                      '备选 1','雨滴.mov','天上月亮','水面倒影','建议复看','解码失败',
                      '整件平均相似度','仅分析了部分原片','vision/abc-01.jpg'):
            self.assertIn(token,html)
        self.assertEqual(html.count('class="flag"'),1)
        for j in [1,2]:
            for k in [1,2,3]:
                self.assertIn(f'frames/01-{j}-{k}.jpg',html)

    def test_preview_has_images_and_no_movie_access(self):
        html = self.render(True)
        self.assertNotIn('<video',html)
        self.assertNotIn('build/film.mp4',html)
        self.assertNotIn('data-play="',html)
        self.assertIn('分镜预览',html)
        self.assertIn('frames/01-1-1.jpg',html)

    def test_untrusted_metadata_cannot_create_html_or_load_files(self):
        bad = '</title><script>alert(1)</script><img src="https://example.test/x" onerror="x">'
        self.info['title']=bad
        self.info['scenes'][0]['cues'][0]['text']=bad
        v = self.report['vision']
        v.update(model=bad)
        v['inventory'][0].update(name=bad,thumb='../sensitive.jpg')
        v['inventory'][0]['related'][0]['query']=bad
        v['decisions'][0].update(query=bad,reasons=[bad],rejected_short=[bad])
        v['decisions'][0]['chosen'].update(name=bad,thumb='vision/../sensitive.jpg')
        v['issues'][0]['reason']=bad
        html = self.render()
        self.assertEqual(html.count('<script>'),1)
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('src="https:',html)
        self.assertNotIn('sensitive.jpg',html)
        self.assertNotIn(bad,html)
        self.assertIn("default-src 'none'",html)

    def test_empty_material_plan(self):
        self.report['vision'].update(inventory=[],decisions=[],issues=[])
        html = self.render()
        self.assertIn('本期没有入选的外部画面',html)
        self.assertIn('本期没有需要识别的素材',html)
        self.assertEqual(self.stats['assets'],0)


if __name__ == '__main__':
    unittest.main()
