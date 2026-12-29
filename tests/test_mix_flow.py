"""Exercise the public CLI through rendering and review. No provider requests."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cut
import doubao
import review
import studio
import tts_local


def story():
    """A pre-mixing storyboard. No pacing, material, library or source paths."""
    return dict(
        title='两扇窗',
        editorial=dict(mode='story', topic='两扇窗的故事', question='打开了几扇窗',
                       audience='儿童', premise='故事为虚构', angle='观察颜色和先后次序',
                       counterpoint='窗户可以并排出现', discarded='去掉窗外风景', voice='轻松'),
        scenes=[
            dict(role='example', text='红窗打开了。', kind='diagram',
                 draw=[dict(op='rect', x=640, y=400, w=240, h=260, fill='coral')]),
            dict(role='example', text='蓝窗打开了。', kind='diagram',
                 draw=[dict(op='rect', x=960, y=400, w=240, h=260, fill='mint')]),
            dict(role='view', text='一共有两扇窗。', kind='diagram',
                 draw=[dict(op='circle', x=960, y=400, r=150, fill='gold'),
                       # A small label gives the reviewer a real repair to make.
                       dict(op='text', text='两扇窗', size=29, x=320, y=240, fill='cream')]),
        ])


def local_assets(folder):
    """Different center colors make it possible to verify decoded frames, not just metadata."""
    red = Image.new('RGB', (960, 540), '#df3435')
    red.paste('white', (40, 20, 90, 520))
    red.save(folder / '红窗.png')
    data = bytearray()
    for j in range(12):
        blue = Image.new('RGB', (320, 180), '#243bd7')
        blue.paste('white', (10 + j*3, 10, 35 + j*3, 170))
        data.extend(blue.tobytes())
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                    '-s', '320x180', '-r', '4', '-i', 'pipe:0', '-an', '-c:v', 'mpeg4',
                    '-pix_fmt', 'yuv420p', '-threads', '1', str(folder / '蓝窗.mp4')],
                   input=data, check=True, timeout=20)


class MixedExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.media = root / '我的素材'
        self.media.mkdir()
        self.plan = root / '旧分镜.json'
        self.out = root / '成片'
        self.args = ['--plan', str(self.plan), '--media', str(self.media), '--own-media', '--no-library']

    def test_missing_required_before_doubao(self):
        data = story()
        data['scenes'][0]['material'] = dict(query='红窗', prefer='footage', required=True)
        self.plan.write_text(json.dumps(data), encoding='utf-8')
        tasks = self.plan.with_name('生成任务.json')
        with patch.object(doubao, 'quote') as quote, patch.object(doubao, 'prepare') as prepare, \
                patch.object(doubao.api, 'synthesize') as send:
            for flags in (['--check', '--tasks', str(tasks)], ['两扇窗', '-o', str(self.out)]):
                log = io.StringIO()
                with self.subTest(flags=flags), contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    code = studio.main(self.args + ['--mode', 'doubao'] + flags)
                    self.assertEqual(code, 1, log.getvalue())
                    self.assertIn('必需素材未配齐', log.getvalue())
                    self.assertFalse(self.out.exists())
            quote.assert_not_called()
            prepare.assert_not_called()
            send.assert_not_called()
        self.assertEqual(json.loads(tasks.read_bytes())['tasks'][0]['shot'], 1)

    def test_legacy_story_real_export_and_review(self):
        if not all((tts_local.DIRECTORY / name).is_file() for name in tts_local.FILES):
            self.skipTest('未安装包内离线音色')
        if not all(shutil.which(name) for name in ('ffmpeg', 'ffprobe')):
            self.skipTest('未安装 FFmpeg')
        local_assets(self.media)
        self.plan.write_text(json.dumps(story()), encoding='utf-8')
        original = review.process

        def review_without_originals(*args, **kwargs):
            # Review and post-export reports should work from the selected project alone.
            self.media.rename(self.media.with_name('已移走的原件'))
            return original(*args, **kwargs)

        log = io.StringIO()
        with patch.object(cut, 'prepare', wraps=cut.prepare) as voice, \
                patch.object(review, 'process', side_effect=review_without_originals), \
                patch.object(review, 'restore', wraps=review.restore) as restore, \
                contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            code = studio.main(self.args + ['两扇窗', '--mode', 'local', '--height', '720',
                                            '--review', 'auto', '-o', str(self.out)])
            self.assertEqual(code, 0, log.getvalue())
            voice.assert_called_once()
            self.assertGreaterEqual(restore.call_count, 1, log.getvalue())

        def read(name):
            return json.loads((self.out / name).read_bytes())

        self.assertNotIn('pacing', read('project.json'))
        self.assertTrue((self.out / 'selected.json').is_file())
        initial = read('review/initial.json')['scenes']
        timeline = read('build/timeline.json')['scenes']
        self.assertEqual([s['kind'] for s in timeline], ['material', 'material', 'diagram'])
        report = read('review.json')
        self.assertTrue(report['summary']['changed'], report['attempts'])
        self.assertEqual(report['final_sha256'], cut.digest(self.out / 'build/film.mp4'))
        check = read('check.json')
        self.assertEqual(check['materials']['material_shots'], 2)
        self.assertTrue(all(s['voice'] == 'local' for s in check['sound']))
        self.assertTrue((self.out / '素材导演台.html').is_file())
        credits = (self.out / '素材署名.txt').read_text(encoding='utf-8')
        for i, kind in enumerate(('photo', 'footage')):
            clip, = timeline[i]['clips']
            self.assertEqual(clip['kind'], kind)
            self.assertEqual(clip['sha256'], initial[i]['clips'][0]['sha256'])
            self.assertEqual(clip['sha256'], cut.digest(self.out / clip['file']))
            self.assertIn(clip['title'], credits)
            with Image.open(self.out / 'frames' / f'{i+1:02}-1-2.jpg') as frame:
                r, _, b = frame.convert('RGB').getpixel((frame.width//2, frame.height//2))
                self.assertGreater(r-b if i == 0 else b-r, 90)


if __name__ == '__main__':
    unittest.main()
