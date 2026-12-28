"""Double-click, imported storyboard, and transparent error paths."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import director
import studio


class QuickStartTest(unittest.TestCase):
    def test_default_and_user_storyboard(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(studio.quick_plan(root), root / 'examples/candles.json')
            (root / 'story.json.txt').touch()
            with self.assertRaises(ValueError):
                studio.quick_plan(root)
            (root / 'story.json').touch()
            self.assertEqual(studio.quick_plan(root), root / 'story.json')

    def test_candle_plan(self):
        data = director.unpack((ROOT / 'examples/candles.json').read_text(encoding='utf-8'))
        self.assertEqual(len(data['scenes']), 9)
        self.assertEqual(sum(len(s['captions']) for s in data['scenes']), 36)

    def test_existing_quick_copy_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'episode'
            (path / 'build').mkdir(parents=True)
            source = path / 'build/film.mp4'
            source.write_bytes(b'new')
            target = studio.export_quick(path)
            self.assertEqual(target.read_bytes(), b'new')
            target.write_bytes(b'old')
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(studio.export_quick(path), source)
            self.assertEqual(target.read_bytes(), b'old')
            self.assertEqual(source.read_bytes(), b'new')

    def test_quick_is_local_and_selects_requested_plan(self):
        with patch.dict(os.environ, {'YOULIAO_AI':'codex', 'YOULIAO_MODEL':'mymodel'}), \
             patch.object(director, 'direct', side_effect=AssertionError('external provider')), \
             patch.object(studio, 'build', return_value=Path('run')) as build, \
             patch.object(studio, 'export_quick', return_value='run.mp4'), \
             contextlib.redirect_stdout(io.StringIO()):
            plan = ROOT / 'examples/diagram.json'
            self.assertEqual(studio.main(['--quick', '--plan', str(plan)]), 0)
            topic, data, out, mode, height, preview, voice = build.call_args.args
            self.assertEqual(topic, data['editorial']['topic'])
            self.assertEqual(out.parent, Path('videos'))
            self.assertEqual((mode, height, preview, voice), ('local', 1080, False, None))

    def test_no_substitution_after_error(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(studio, 'build', side_effect=AssertionError('unexpected render')), \
             contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            invalid = Path(folder) / 'story.json'
            invalid.write_text('not json', encoding='utf-8')
            self.assertEqual(studio.main(['--quick', '--plan', str(invalid)]), 1)
            for args in [['--ai','codex'], ['--model=x'], ['我的新选题'], ['--mode','say']]:
                with self.assertRaises(SystemExit):
                    studio.arguments(['--quick'] + args)
