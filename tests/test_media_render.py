"""Small local media fixtures. No API calls, user assets or separate skills."""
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
import media_render as media
from runtime_env import activate
activate()


class PhotoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / '照片.png'
        im = Image.new('RGB', (400, 100), 'red')
        im.paste('blue', (200, 0, 400, 100))
        im.save(self.path)

    def test_focal_point_and_frame_ownership(self):
        left, other = list(media.frames(self.path, 'photo', 2, 24, focus=(0, .5)))
        self.assertEqual((left.size, left.mode), ((1920, 1080), 'RGB'))
        left.paste('black', (0, 0, 1920, 1080))
        self.assertEqual(other.getpixel((960, 540)), (255, 0, 0))
        right = next(media.frames(self.path, 'ai_image', 1, 24, focus=(1, .5)))
        self.assertEqual(right.getpixel((960, 540)), (0, 0, 255))

    def test_keep_full_screenshot_and_soft_background(self):
        frame = next(media.frames(self.path, 'screen', 1, 24, fit='contain'))
        self.assertEqual(frame.getpixel((0, 540)), (255, 0, 0))
        self.assertEqual(frame.getpixel((1919, 540)), (0, 0, 255))
        self.assertTrue(0 < frame.getpixel((10, 20))[0] < 220)

    def test_offset_preserves_zoom_timing(self):
        im = Image.new('RGB', (160, 90), 'red')
        im.paste('blue', (0, 0, 4, 90))
        im.save(self.path)
        last, = media.frames(self.path, 'photo', 5, 24, motion='push', offset=4)
        first = next(media.frames(self.path, 'photo', 5, 24, motion='pull'))
        self.assertEqual(first, last)
        self.assertGreater(last.getpixel((0, 540))[0], 220)
        self.assertEqual(list(media.frames(self.path, 'photo', 1, 24, offset=1)), [])

    def test_exif_and_warnings(self):
        p = self.path.with_suffix('.jpg')
        exif = Image.Exif()
        exif[274] = 6
        Image.new('RGB', (64, 128)).save(p, exif=exif)
        info = media.inspect_asset(p, 'photo')
        self.assertEqual((info['width'], info['height'], info['duration']), (128, 64, None))
        self.assertIn('黑帧', str(info['warnings']))
        self.assertIn('480', str(info['warnings']))

    def test_transparency_and_bad_input(self):
        Image.new('RGBA', (128, 64), (255, 255, 255, 0)).save(self.path)
        picture = next(media.frames(self.path, 'screen', 1, 24))
        self.assertEqual(picture.getpixel((0, 0)), (20, 32, 57))
        Image.new('RGB', (8193, 2)).save(self.path)
        with self.assertRaises(ValueError):
            media.inspect_asset(self.path, 'photo')
        self.path.write_bytes(b'not a png')
        with self.assertRaises(ValueError):
            media.inspect_asset(self.path, 'photo')

    def test_limits(self):
        for args in [dict(n=0), dict(n=3, fps=0), dict(n=4, offset=-1), dict(n=1, start=.5),
                     dict(n=2, offset=3), dict(n=1, motion='warp'), dict(n=1, fit='stretch'),
                     dict(n=1, focus=(0, float('nan'))), dict(n=58_000)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                list(media.frames(self.path, 'screen', **{'fps': 24, **args}))
        with self.assertRaises(ValueError):
            media.inspect_asset(self.path, 'ai_video')
        with self.assertRaises(ValueError):
            media.inspect_asset('https://example.invalid/a.png', 'photo')

    def test_no_file_protocol_or_source_audio(self):
        cmd = media._cmd(0, 'scale=96:54', 2)
        self.assertEqual(cmd[cmd.index('-protocol_whitelist') + 1], 'fd')
        self.assertEqual(cmd[cmd.index('-i') + 1], 'fd:')
        self.assertEqual(cmd[cmd.index('-map') + 1], '0:V:0')
        for switch in ['-an', '-sn', '-dn']:
            self.assertIn(switch, cmd)
        with patch('media_render.subprocess.run', side_effect=subprocess.TimeoutExpired(cmd, 25)):
            with self.assertRaises(ValueError):
                media._capture(self.path, cmd)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class MovieTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name) / '片段.mp4'
        data = b'\xff\0\0' * (64*48*2) + b'\0\0\xff' * (64*48*2)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                        '-s', '64x48', '-r', '4', '-i', 'pipe:0', '-an', '-c:v', 'mpeg4',
                        '-pix_fmt', 'yuv420p', '-threads', '1', str(cls.path)],
                       input=data, timeout=20, check=True)

    def test_hold_last_frame_without_looping(self):
        info = media.inspect_asset(self.path, 'footage')
        self.assertAlmostEqual(info['duration'], 1.)
        colors = [frame.getpixel((960, 540))
                  for frame in media.frames(self.path, 'ai_video', 7, 4)]
        self.assertEqual(len(colors), 7)
        self.assertTrue(all(r > 200 for r, g, b in colors[:2]))
        self.assertTrue(all(b > 200 for r, g, b in colors[2:]))
        last, = media.frames(self.path, 'screen', 7, 4, offset=6)
        self.assertEqual(last.getpixel((960, 540)), colors[-1])

    def test_start_and_contain(self):
        frames = list(media.frames(self.path, 'screen', 2, 4, start=.5, fit='contain'))
        self.assertTrue(all(frame.getpixel((960, 540))[2] > 200 for frame in frames))
        self.assertLess(frames[0].getpixel((40, 540))[2], 180)
        self.assertEqual(media.inspect_asset(self.path, 'screen', .75)['width'], 64)
        with self.assertRaises(ValueError):
            media.inspect_asset(self.path, 'footage', 1)

    def test_renamed_playlist_is_rejected(self):
        playlist = self.path.with_name('playlist.mp4')
        playlist.write_text('#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\n片段.mp4\n#EXT-X-ENDLIST\n')
        with self.assertRaises(ValueError):
            media.inspect_asset(playlist, 'footage')


if __name__ == '__main__':
    unittest.main()
