"""Synthetic pixel fixtures exercise shot analysis without a network or an AI model."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import shot_scan
from runtime_env import activate

activate()


class PhotoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'照片.png'

    def test_salient_subject_and_aspect_ratio(self):
        im = Image.new('RGB',(512,1024),'#10142a')
        ImageDraw.Draw(im).ellipse((330,200,436,310), fill='#fff9ed')
        im.save(self.path)
        result = shot_scan.scan(self.path,'photo')
        self.assertIsNone(result['duration'])
        self.assertEqual(len(result['frames']),1)
        frame = result['frames'][0]
        self.assertEqual(frame['time'],0)
        self.assertEqual(frame['image'].mode,'RGB')
        self.assertEqual(frame['image'].size,(128,256))
        self.assertEqual(frame['motion'],0)
        self.assertAlmostEqual(frame['focus'][0],.75,delta=.07)
        self.assertAlmostEqual(frame['focus'][1],.25,delta=.07)
        self.assertGreater(frame['quality'],.3)

    def test_sharpness_and_blank(self):
        im = Image.new('RGB',(200,200),'black')
        im.save(self.path)
        row = shot_scan.scan(self.path,'screen')['frames'][0]
        self.assertEqual(row['focus'],[.5,.5])
        self.assertEqual(row['quality'],0)
        for x in range(0,200,20):
            im.paste('white',(x,0,x+10,200))
        im.save(self.path)
        clear = shot_scan.scan(self.path,'screen')['frames'][0]
        im.filter(ImageFilter.GaussianBlur(4)).save(self.path)
        blurred = shot_scan.scan(self.path,'screen')['frames'][0]
        self.assertGreater(clear['sharpness'],blurred['sharpness'])
        self.assertGreater(clear['quality'],blurred['quality'])
        self.assertEqual(shot_scan.infer_focus(im),clear['focus'])

    def test_refuse_time_overruns_symlinks_and_mislabelled_inputs(self):
        Image.new('RGB',(8,8)).save(self.path)
        for kw in [dict(seconds=61),dict(seconds=float('nan')),dict(seconds=True),
                   dict(start=-1),dict(start=.1),dict(seconds=0)]:
            with self.assertRaises(ValueError):
                shot_scan.scan(self.path, 'photo', **kw)
        with self.assertRaises(ValueError):
            shot_scan.scan(self.path, 'footage')
        alias = self.root/'alias.png'
        try:
            alias.symlink_to(self.path)
        except OSError:
            self.skipTest('当前环境不允许建立符号链接')
        with self.assertRaises(ValueError):
            shot_scan.scan(alias,'photo')

    def test_cap_and_fd_only(self):
        p = self.root/'empty.mp4'
        p.write_bytes(b'x')
        with patch('shot_scan.media._probe',return_value=(256,128,700.,.5)), \
                patch('shot_scan.media._capture',return_value=b'\0'*(3*256*256)) as run:
            result = shot_scan.scan(p,'footage',start=45)
            cmd = run.call_args.args[1]
            self.assertEqual(cmd[cmd.index('-i')+1],'fd:')
            self.assertEqual(cmd[cmd.index('-protocol_whitelist')+1],'fd')
            self.assertEqual(cmd[cmd.index('-frames:v')+1],'480')
            for flag in ('-an','-sn','-dn'):
                self.assertIn(flag,cmd)
            self.assertEqual(result['frames'][0]['image'].size,(256,256))
            self.assertTrue(result['truncated'])
            self.assertEqual(result['end'],45.125)
            run.return_value = b'bad'
            with self.assertRaises(ValueError):
                shot_scan.scan(p,'footage')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class VideoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name)/'两段式.mp4'
        # A block starts moving in the middle of the first shot. The second
        # shot has a one-frame flash, but no additional edit.
        frames = []
        for i in range(32):
            im = Image.new('RGB',(160,90),'#14324f' if i<16 else '#cc7517')
            if i < 16:
                x = 16 + min(8,max(0,i-4))*12
                ImageDraw.Draw(im).rectangle((x,22,x+24,62), fill='#b3d7d0')
            if i == 24:
                im.paste('white',(0,0,160,90))
            frames.append(im.tobytes())
        subprocess.run(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','rgb24',
                        '-s','160x90','-r','8','-i','pipe:0','-an','-pix_fmt','yuv420p',
                        '-c:v','libx264','-threads','1','-crf','12',str(cls.path)],
                       input=b''.join(frames),check=True,timeout=25)

    def test_segments_peak_and_flash(self):
        data = shot_scan.scan(self.path,'footage',duration=4.)
        self.assertFalse(data['truncated'])
        self.assertEqual(data['rate'],8)
        self.assertEqual(len(data['frames']),32)
        self.assertEqual([(s['start'],s['end']) for s in data['segments']],[(0.,2.),(2.,4.)])
        a,b = data['segments']
        self.assertTrue(.5 <= a['peak'] <= 1.5)
        self.assertGreater(a['moment'],b['moment'])
        self.assertTrue(data['frames'][16]['cut'])
        self.assertEqual(data['frames'][16]['motion'],0)
        self.assertTrue(data['frames'][24]['flash'])
        self.assertEqual(data['frames'][24]['quality'],0)
        for i, row in enumerate(data['frames']):
            self.assertEqual(row['time'],i/8)
            self.assertEqual(row['image'].size,(256,144))
            for field in ('motion','quality','sharpness','brightness','contrast'):
                self.assertTrue(0 <= row[field] <= 1)

    def test_late_window_in_absolute_seconds(self):
        data = shot_scan.scan(self.path,'screen',start=1.5,seconds=1.1)
        self.assertEqual(data['start'],1.5)
        self.assertEqual(data['end'],2.6)
        self.assertEqual(data['duration'],4.)
        self.assertEqual(len(data['frames']),9)
        self.assertTrue(data['truncated'])
        self.assertEqual(data['segments'][1]['start'],2.)
        with self.assertRaises(ValueError):
            shot_scan.scan(self.path,'footage',start=2.,duration=1.)
        with self.assertRaises(ValueError):
            shot_scan.scan(self.path,'footage',duration=float('nan'))


if __name__ == '__main__':
    unittest.main()
