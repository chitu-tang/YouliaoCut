"""ComfyUI protocol with fake HTTP replies only. No model or server required."""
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
import generate_media as gen
from media_library import scan
from runtime_env import activate
activate()


def node(kind, **kw):
    return {'class_type': kind, 'inputs': kw, '_meta': {'title': 'discard this metadata'}}


def workflow():
    return {
        '1': node('CheckpointLoaderSimple', ckpt_name='example.safetensors'),
        '2': node('CLIPTextEncode', clip=['1', 1], text='插画 {{PROMPT}}'),
        '3': node('CLIPTextEncode', clip=['1', 1], text='文字'),
        '4': node('EmptyLatentImage', width=640, height=360, batch_size=1),
        '5': node('KSampler', positive=['2', 0], negative=['3', 0], model=['1', 0],
                  latent_image=['4', 0], seed=123, steps=20, cfg=7,
                  sampler_name='euler', scheduler='normal', denoise=1),
        '6': node('VAEDecode', samples=['5', 0], vae=['1', 2]),
        '7': node('SaveImage', images=['6', 0], filename_prefix='ComfyUI'),
    }


def reply(data, code=200):
    stream = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    stream.status = code
    return stream


class LocalGeneratorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.tasks = root / '生成任务.json'
        self.workflow = root / 'workflow.json'
        self.out = root / '素材'
        self.args = [str(self.tasks), str(self.workflow), '--out', str(self.out)]
        self.task = dict(shot=3, cue=1, kind='ai_image', prompt='猫咪“仰望月亮”', tags=['月亮'])
        self.graph = workflow()
        self.prefix = 'ai_003_01_aaaaaaaaaaaa'
        for target in ('http.client.HTTPConnection', 'uuid.uuid4', 'time.sleep'):
            patched = patch('generate_media.' + target)
            self.addCleanup(patched.stop)
            setattr(self, target.split('.')[-1], patched.start())
        self.uuid4.return_value.hex = 'a'*32
        self.client = self.HTTPConnection.return_value
        self.request = self.client.request

    def run_cli(self, *extra, tasks=None):
        self.tasks.write_text(json.dumps({'tasks': tasks or [self.task]}))
        self.workflow.write_text(json.dumps(self.graph))
        self.log = io.StringIO()
        with contextlib.redirect_stdout(self.log), contextlib.redirect_stderr(self.log):
            return gen.main([*self.args, *extra])

    def replies(self, payload, suffix='.png', **changes):
        item = dict(filename=self.prefix + '_00001_' + suffix, type='output', subfolder='')
        item.update(changes)
        status = {'completed': True, 'status_str': 'success'}
        result = {'job-id': {'status': status, 'outputs': {'7': {'images': [item]}}}}
        self.client.getresponse.side_effect = [
            reply({'prompt_id': 'job-id'}), reply({}), reply(result), reply(payload),
        ]

    def test_no_request_without_explicit_confirmation(self):
        self.assertEqual(self.run_cli(), 0)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.run_cli('--confirm-local', tasks=[self.task, self.task]), 1)
        self.assertEqual(self.run_cli('--port', '65536', '--confirm-local'), 1)
        self.HTTPConnection.assert_not_called()

    def test_protocol_review_gate_and_approval(self):
        data = io.BytesIO()
        Image.new('RGB', (96, 54), 'orange').save(data, format='PNG')
        self.replies(data.getvalue())
        jobs = [dict(self.task, shot=1, prompt='不同的任务'), self.task]
        self.assertEqual(self.run_cli('--shot', '3', '--cue', '1', '--confirm-local', tasks=jobs), 0)
        for call in self.HTTPConnection.call_args_list:
            self.assertEqual(call.args, ('127.0.0.1', 8188))
        post, wait, history, view = self.request.call_args_list
        self.assertEqual(post.args[:2], ('POST', '/prompt'))
        self.assertEqual(post.args[3], {'Content-Type': 'application/json'})
        graph = json.loads(post.args[2])['prompt']
        self.assertEqual(graph['2']['inputs']['text'], '插画 猫咪“仰望月亮”')
        self.assertEqual(graph['3']['inputs']['text'], '文字')
        self.assertNotIn('_meta', graph['1'])
        self.assertEqual(wait.args, ('GET', '/history/job-id'))
        self.assertEqual(history.args, wait.args)
        self.assertTrue(view.args[1].startswith('/view?filename=' + self.prefix))
        self.assertEqual(self.client.close.call_count, 4)
        self.assertFalse(scan(self.out, own=True)[0])
        side = self.out / (self.prefix + '.png.json')
        meta = json.loads(side.read_text(encoding='utf-8'))
        self.assertIs(meta['reviewed'], False)
        self.assertEqual(meta['kind'], 'ai_image')
        meta['reviewed'] = True
        side.write_text(json.dumps(meta))
        self.assertFalse(scan(self.out)[0])  # Pending license still blocks selection.
        meta.update(author='测试作者', license='自制测试图')
        side.write_text(json.dumps(meta))
        assets, rejected = scan(self.out)
        self.assertEqual(rejected, [])
        self.assertEqual(assets[0]['sha256'], meta['sha256'])

    def test_disallowed_nodes_parameters_and_links(self):
        for key, invalid in [
            ('8', node('PythonCode')), ('8', node('PaidApiNode')), ('8', node('LoadImage')),
            ('1', node('CheckpointLoaderSimple', ckpt_name='model.ckpt')),
            ('1', node('CheckpointLoaderSimple', ckpt_name='../other.safetensors')),
            ('2', node('CLIPTextEncode', text='no marker')),
            ('2', node('CLIPTextEncode', text=gen.MARK, api_key='do not log this')),
            ('3', node('CLIPTextEncode', text=gen.MARK)),
            ('3', node('CLIPTextEncode', text='https://example.invalid/')),
            ('4', node('EmptyLatentImage', batch_size=5)),
            ('5', node('KSampler', positive=['3', 0], negative=['2', 0])),
            ('5', node('KSampler', positive=['2', 0], negative=['2', 0])),
            ('7', node('SaveVideo', video=['6', 0])),
            ('7', node('SaveImage', images=['999', 0])),
        ]:
            self.graph = {**workflow(), key: invalid}
            with self.subTest(node=invalid):
                self.assertEqual(self.run_cli('--confirm-local'), 1)
                self.assertNotIn('do not log', self.log.getvalue())
        self.HTTPConnection.assert_not_called()

    def test_no_retry_or_redirect(self):
        for code in (301, 302, 307, 400, 503):
            self.request.reset_mock()
            self.client.getresponse.return_value = reply(b'private server message', code)
            self.assertEqual(self.run_cli('--confirm-local'), 1)
            self.request.assert_called_once()
            self.assertNotIn('private server message', self.log.getvalue())
        self.client.getresponse.side_effect = TimeoutError()
        self.request.reset_mock()
        self.assertEqual(self.run_cli('--confirm-local'), 1)
        self.request.assert_called_once()

    def test_output_must_belong_to_job(self):
        for invalid in [dict(subfolder='..'), dict(type='input'), dict(filename='other.png'),
                        dict(filename='../other.png'), dict(filename=self.prefix + '_1.mp4')]:
            self.request.reset_mock()
            self.replies(b'', **invalid)
            self.assertEqual(self.run_cli('--confirm-local'), 1)
            self.assertEqual(self.request.call_count, 3)
        self.replies(b'invalid')
        self.assertEqual(self.run_cli('--confirm-local'), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_mock_video_with_real_decoder(self):
        movie = self.tasks.with_suffix('.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=c=orange:s=96x54:d=1', '-an', '-c:v', 'mpeg4', str(movie)],
                       check=True, timeout=20)
        self.task['kind'] = 'ai_video'
        self.graph['4'] = node('EmptyHunyuanLatentVideo', width=640, height=360, batch_size=1, length=25)
        self.graph['8'] = node('CreateVideo', images=['6', 0], fps=24)
        self.graph['7'] = node('SaveVideo', video=['8', 0], format='mp4', codec='h264')
        self.replies(movie.read_bytes(), '.mp4')
        self.assertEqual(self.run_cli('--confirm-local'), 0)
        side = self.out / (self.prefix + '.mp4.json')
        self.assertEqual(json.loads(side.read_text(encoding='utf-8'))['kind'], 'ai_video')
        self.assertFalse(scan(self.out, own=True)[0])


if __name__ == '__main__':
    unittest.main()
