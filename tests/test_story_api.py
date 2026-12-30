"""Entirely offline one-story request, billing and recovery boundaries."""
import base64
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import story_api as story


class WholeStory(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.output = stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(patch.object(story, 'CACHE', self.home / 'doubao-story'))
        stack.enter_context(patch.object(story.api.http.client, 'HTTPSConnection',
                                         side_effect=AssertionError('network forbidden')))
        stack.enter_context(patch.object(story.sys.stdin, 'isatty', return_value=False))
        self.key = 'not-a-credential-for-offline-tests'
        self.read = stack.enter_context(patch.object(story, 'read_key', return_value=self.key))
        self.alignment = [dict(event='alignment', text='月亮。', words=[])]
        self.send = stack.enter_context(patch.object(story.api, 'synthesize',
                                                     return_value=(b'offline audio', self.alignment)))
        self.scenes = [dict(text=t) for t in ('月亮。', '在哪儿？', '月亮。')]
        self.direction = dict(instruction='先放轻，转为惊喜。', speed=.97, internal='not-for-the-cloud')

    def quote(self, **kwargs):
        items = [dict(groups=[dict(text=s['text'])]) for s in self.scenes]
        return story.quote(self.scenes, dict(items=items, story_direction=self.direction), **kwargs)

    def perform(self, **kwargs):
        plan = self.quote(**kwargs)
        return story.obtain(plan, plan['token'], self.key)

    def test_quote_and_cancellation_are_read_only(self):
        plan = self.quote(fresh='moon15')
        self.assertEqual(list(plan['due']), [1])
        self.assertEqual(plan['units'], 17)
        self.assertIn('待发 1 次', self.output.getvalue())
        self.assertIn('0.00255 元', self.output.getvalue())
        self.assertIn('月亮。在哪儿？月亮。', self.output.getvalue())
        self.assertIn(self.direction['instruction'], self.output.getvalue())
        with self.assertRaisesRegex(ValueError, '未提交'):
            story.obtain(plan)
        with patch.object(story.sys.stdin, 'isatty', return_value=True), patch('builtins.input', return_value=''):
            with self.assertRaisesRegex(ValueError, '取消'):
                story.obtain(plan)
        with self.assertRaisesRegex(ValueError, '确认码'):
            story.obtain(plan, 'wrong')
        self.read.assert_not_called()
        self.send.assert_not_called()
        self.assertFalse(story.CACHE.exists())

    def test_exactly_one_request_and_one_raw_record(self):
        plan = self.quote(fresh='moon15')
        with patch.object(story.sys.stdin, 'isatty', return_value=True), patch('builtins.input', return_value='YES'):
            entry, take = story.obtain(plan)
        self.read.assert_called_once()
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args, ('月亮。在哪儿？月亮。', plan['voice'], self.key))
        kw = self.send.call_args.kwargs
        self.assertEqual(kw['direction'], dict(instruction='先放轻，转为惊喜。', speed=.97))
        self.assertEqual(kw['request_id'], take['request_id'])
        self.assertEqual(take['source'], 'api')
        self.assertEqual(take['batch'], 'moon15')
        self.assertEqual(take['audio_sha256'], entry['audio_sha256'])
        self.assertEqual(entry['alignment'], self.alignment)
        self.assertEqual(base64.b64decode(entry['mp3']), b'offline audio')
        folder = story.CACHE / 'batch-moon15'
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ['001.json', 'manifest.json'])
        self.assertEqual(json.loads((folder / '001.json').read_bytes()), entry)
        for f in folder.iterdir():
            self.assertNotIn(self.key.encode(), f.read_bytes())
        self.assertNotIn(self.key, self.output.getvalue())

    def test_fresh_never_imports_an_ordinary_or_directed_take(self):
        self.perform()
        direct = self.home / 'doubao-directed' / 'batch-new'
        direct.mkdir(parents=True)
        (direct / '001.json').write_text('bad old file')
        self.assertEqual(self.perform()[1]['source'], 'cache')
        a = self.perform(fresh='new')[1]
        b = self.perform(fresh='another')[1]
        self.assertEqual(self.send.call_count, 3)
        self.assertNotEqual(a['request_id'], b['request_id'])
        with self.assertRaisesRegex(ValueError, '已开始'):
            self.quote(fresh='new')
        plan = self.quote(resume='new')
        self.assertIsNone(plan['token'])
        self.assertFalse(plan['due'])
        _, take = story.obtain(plan)
        self.assertEqual(take, dict(a, source='batch'))
        self.assertEqual(self.send.call_count, 3)
        self.read.assert_not_called()

    def test_boundaries_change_without_changing_the_requested_performance(self):
        self.perform(fresh='demo')
        self.scenes = [dict(text='月亮。在哪儿？'), dict(text='月亮。')]
        self.assertEqual(self.perform(resume='demo')[1]['source'], 'batch')
        self.scenes[-1]['text'] = '月亮！'
        with self.assertRaisesRegex(ValueError, '已变化'):
            self.quote(resume='demo')
        self.send.assert_called_once()

    def test_approval_binds_text_direction_speed_voice_batch_and_cost(self):
        plan = self.quote(fresh='a')
        token = plan['token']
        self.assertEqual(len(token), 24)
        self.assertNotEqual(token, self.quote(fresh='b')['token'])
        self.assertNotEqual(token, self.quote(fresh='a', choice='youyou')['token'])
        with patch.object(story, 'price', return_value='9'):
            self.assertNotEqual(token, self.quote(fresh='a')['token'])
        for k, value in [('instruction', '连贯地读。'), ('speed', .96)]:
            with patch.dict(self.direction, {k: value}):
                self.assertNotEqual(token, self.quote(fresh='a')['token'])
        self.scenes[0]['text'] = '月光。'
        with self.assertRaisesRegex(ValueError, '确认码'):
            story.obtain(self.quote(fresh='a'), token)
        changed = deepcopy(plan)
        changed['direction']['instruction'] = '变更口播。'
        with self.assertRaisesRegex(ValueError, '变化'):
            story.obtain(changed, token)
        self.send.assert_not_called()
        self.read.assert_not_called()

    def test_bad_text_direction_and_batch_never_auto_split(self):
        for args in [dict(fresh='a/b'), dict(resume='absent'), dict(fresh='a', resume='b')]:
            with self.assertRaises(ValueError):
                self.quote(**args)
        for bad in [dict(instruction=''), dict(instruction='风\n雨'),
                    dict(instruction='云' * 101), dict(speed=True), dict(speed=1.13)]:
            with patch.dict(self.direction, bad), self.assertRaises(ValueError):
                self.quote()
        for text in [' ', '换\n行', '天' * 451]:
            self.scenes = [dict(text=text)]
            with self.assertRaises(ValueError):
                self.quote()
        self.scenes = [dict(text='天' * 450)]
        self.assertEqual(len(self.quote()['due']), 1)
        with self.assertRaisesRegex(ValueError, '采用稿'):
            story.quote(self.scenes, dict(items=[dict(groups=[dict(text='落雨')])],
                                           story_direction=self.direction))
        self.send.assert_not_called()
        self.assertFalse(story.CACHE.exists())

    def test_uncertain_call_stays_blocked_even_if_pending_flag_lost(self):
        self.send.side_effect = story.api.SeedError('未收到结束事件')
        with self.assertRaises(story.api.SeedError):
            self.perform(fresh='p')
        with self.assertRaisesRegex(ValueError, '未知'):
            self.quote(resume='p')
        (story.CACHE / 'batch-p' / '001.pending').unlink()
        with self.assertRaisesRegex(ValueError, '未知'):
            self.quote(resume='p')
        self.send.assert_called_once()

    def test_explicit_rejection_requires_another_confirmation(self):
        plan = self.quote(fresh='p')
        self.send.side_effect = story.api._failure(403, {})
        with self.assertRaisesRegex(story.api.SeedError, '403'):
            story.obtain(plan, plan['token'], self.key)
        retry = self.quote(resume='p')
        self.assertNotEqual(retry['token'], plan['token'])
        with self.assertRaisesRegex(ValueError, '确认码'):
            story.obtain(retry, plan['token'])
        self.send.assert_called_once()
        self.send.side_effect = None
        self.assertEqual(story.obtain(retry, retry['token'], self.key)[1]['source'], 'api')
        self.assertEqual(self.send.call_count, 2)

    def test_completed_file_cannot_disappear_or_be_overwritten(self):
        plan = self.quote()
        story.obtain(plan, plan['token'], self.key)
        with self.assertRaisesRegex(ValueError, '变化'):
            story.obtain(plan, plan['token'], self.key)
        file = plan['folder'] / '001.json'
        data = json.loads(file.read_bytes())
        data['mp3'] = base64.b64encode(b'changed').decode()
        file.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, '损坏'):
            self.quote()
        file.unlink()
        with self.assertRaisesRegex(ValueError, '缺失'):
            self.quote()
        self.send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
