"""Settings, old projects, command overrides and the actual rendered nameplate."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import art
import branding
import plan
import studio


class NameTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        config = patch.object(branding, 'ROOT', self.root)
        config.start()
        self.addCleanup(config.stop)
        self.setting = self.root / '署名.txt'

    def test_blank_and_imported_files(self):
        content = self.root / '稿件.txt'
        content.write_text('一道彩虹。', encoding='utf-8')
        self.assertEqual(plan.project(content)['channel'], '')
        self.setting.write_text(' \n', encoding='utf-8')
        for example in ['candles', 'diagram', 'walk']:
            data = plan.project(ROOT / 'examples' / f'{example}.json')
            self.assertEqual(data['channel'], '')
            self.assertTrue(all(not s['channel'] for s in plan.plan(data)))
        self.setting.write_text(' 小满的放映室 \r\n', encoding='utf-8-sig')
        for source in (content, ROOT / 'examples/candles.json'):
            self.assertEqual(plan.project(source)['channel'], '小满的放映室')

    def test_priority_and_legacy_names(self):
        self.setting.write_text('常用名字', encoding='utf-8')
        raw = dict(channel='旧片', scenes=[dict(text='甲', channel='嘉宾'), dict(text='乙')])
        for choice, expected in [(None, ['嘉宾', '旧片']), ('', ['', '']), ('新名', ['新名', '新名'])]:
            result = branding.resolve(raw, choice)
            self.assertEqual([s['channel'] for s in plan.plan(result)], expected)
        self.assertEqual(raw['channel'], '旧片')
        self.assertEqual(raw['scenes'][0]['channel'], '嘉宾')
        self.assertEqual(branding.resolve(dict(channel=''))['channel'], '')

    def test_file_and_name_validation(self):
        self.assertEqual(branding.resolve({}, '星'*22)['channel'], '星'*22)
        for bad in ('星'*23, '甲\n乙', '甲\t乙', '试🫡', 42):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                branding.resolve(dict(channel=bad))
        for bad in (b'\xff', b' ' * 1025):
            self.setting.write_bytes(bad)
            with self.assertRaises(ValueError):
                branding.resolve({})
            self.assertEqual(branding.resolve({}, '')['channel'], '')

    def test_flags_apply_even_to_one_click(self):
        example = ROOT / 'examples/diagram.json'
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                patch.object(studio, 'build', return_value=self.root) as run, \
                patch.object(studio, 'export_quick', return_value=self.root / 'film.mp4'):
            with self.assertRaises(SystemExit):
                studio.arguments(['--quick', '--no-channel', '--channel', '某人'])
            for flags, expected in [(['--no-channel'], ''), (['--channel', '新名'], '新名')]:
                self.assertEqual(studio.main(['--quick', '--plan', str(example), *flags]), 0)
                self.assertEqual(run.call_args.args[1]['channel'], expected)
            self.assertEqual(studio.main(['--check', '--plan', str(example), '--channel', '星'*23]), 1)

    def test_no_residual_badge(self):
        plain = Image.new('RGB', (1920, 1080), art.CREAM)
        for name in ('', '小满'):
            frame = art.overlay(plain.copy(), dict(channel=name), [], 0)
            box = ImageChops.difference(plain, frame).getbbox()
            if not name:
                self.assertIsNone(box)
            else:
                self.assertEqual(box[:2], (65, 54))
                self.assertLessEqual(box[3], 123)

    def test_preview_freezes_name_on_cover_and_shots(self):
        raw = json.loads((ROOT / 'examples/diagram.json').read_text(encoding='utf-8'))
        for i, name in enumerate(('', '小满')):
            self.setting.write_text(name, encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                folder = studio.build('剪纸', raw, self.root / str(i), mode='silent', preview=True)
            project = json.loads((folder / 'project.json').read_text(encoding='utf-8'))
            self.assertEqual(project['channel'], name)
            self.assertNotIn('channel', raw)
            timeline = json.loads((folder / 'build/timeline.json').read_text(encoding='utf-8'))
            self.assertTrue(all(s['channel'] == name for s in timeline['scenes']))
        for key in ['cover', 'storyboard']:
            with Image.open(self.root / f'0/build/{key}.jpg') as a, \
                    Image.open(self.root / f'1/build/{key}.jpg') as b:
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())
