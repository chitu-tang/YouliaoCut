"""Offline Commons fixtures. The media test uses a local synthetic clip."""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import stock


def page(license='CC BY-SA 4.0', author='<a>Artist</a>', **fields):
    meta = dict(LicenseShortName=license, LicenseUrl='https://creativecommons.org/licenses/by-sa/4.0/',
                Artist=author, Credit='Own work')
    info = dict(url='https://upload.wikimedia.org/wikipedia/commons/0/00/Fish.jpg?utm_campaign=x',
                width=96, height=64, size=100, mime='image/jpeg', sha1='a' * 40,
                extmetadata={k: {'value': v} for k, v in meta.items()})
    info.update(fields)
    return dict(ns=6, title='File:Fish.jpg', imageinfo=[info])


class StockTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_no_implicit_network_and_no_path_search(self):
        with patch.object(stock, 'request') as request, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stock.main([]), 0)
            for word in ('', '../fish', 'https://example.com', 'name@invalid.test', '123456', 'sk-private'):
                with self.subTest(word=word), self.assertRaises(ValueError):
                    stock.search(word, 'photo')
            for title in ('File:X.jpg', 'X.png|File:Y.png', '../Fish.jpg', r'C:\Fish.jpg'):
                with self.subTest(title=title), self.assertRaises(ValueError):
                    stock.check_name(title)
            request.assert_not_called()

    def test_filter_and_remove_html(self):
        item = stock.candidate(page(author='<a>A &amp; B</a>\n\x1b'))
        self.assertEqual(item['author'], 'A & B')
        self.assertEqual(item['preview'], 'https://commons.wikimedia.org/wiki/File:Fish.jpg')
        self.assertEqual(item['path'], '/wikipedia/commons/0/00/Fish.jpg')
        self.assertEqual(item['license_url'], 'https://creativecommons.org/licenses/by-sa/4.0/')
        for label in ('CC BY-NC 4.0', 'CC BY-ND 4.0', 'Unknown', 'CC BY 4.0'):
            # CC BY does not match the fixture's CC BY-SA license URL.
            with self.subTest(label=label):
                self.assertIsNone(stock.candidate(page(label)))
        for label in ('Public domain', 'CC0', 'CC0 1.0'):
            self.assertEqual(stock.candidate(page(label, author=''))['license'], label)
        for fields in [dict(mime='image/svg+xml'), dict(width=8193), dict(height=0),
                       dict(size=stock.MAX_FILE + 1), dict(sha1='bad'), dict(author=''),
                       dict(url='http://upload.wikimedia.org/wikipedia/commons/0/00/Fish.jpg'),
                       dict(url='https://upload.wikimedia.org.evil.test/wikipedia/commons/0/00/Fish.jpg'),
                       dict(url='https://upload.wikimedia.org/wikipedia/commons/0/00/Other.jpg')]:
            with self.subTest(fields=fields):
                self.assertIsNone(stock.candidate(page(**fields)))

    @patch.object(stock, 'request')
    def test_busy_fallback_and_recheck(self, request):
        ok = dict(query=dict(pages=[page(), page('Unknown')]))
        request.side_effect = [dict(error=dict(code='cirrussearch-too-busy-error')), ok, ok, ok]
        out = self.root / 'list.json'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stock.main(['search', 'fish', '-o', str(out)]), 0)
        self.assertIn('generator=allpages', request.call_args.args[1])
        data = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual(len(data), 1)
        data[0]['path'] = 'https://elsewhere.test/'
        out.write_text(json.dumps(data), encoding='utf-8')
        args = argparse.Namespace(list=out, pick=1, file=None)
        self.assertEqual(stock.selected(args)['path'], '/wikipedia/commons/0/00/Fish.jpg')
        data[0]['license'] = 'Public domain'
        out.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '变更'):
            stock.selected(args)
        self.assertTrue(all(c.args[0] == stock.API for c in request.call_args_list))

    @patch.object(stock.http.client, 'HTTPSConnection')
    def test_refuse_redirect_and_size_mismatch(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 302
        with self.assertRaisesRegex(ValueError, '302'):
            stock.request(stock.API, '/', 5)
        response.status = 200
        response.length = 6
        with self.assertRaisesRegex(ValueError, '大小'):
            stock.request(stock.API, '/', 5)
        response.length = None
        response.read.side_effect = [b'123456', b'1234', b'']
        with self.assertRaisesRegex(ValueError, '过大'):
            stock.request(stock.HOST, '/', 5, self.root / 'long')
        with self.assertRaisesRegex(ValueError, '不完整'):
            stock.request(stock.HOST, '/', 5, self.root / 'short')
        self.assertEqual(connection.return_value.close.call_count, 4)

    def test_bad_hash_prevents_publication(self):
        with patch.object(stock, 'request', return_value='b' * 40), patch.object(stock, 'process') as proc:
            with self.assertRaisesRegex(ValueError, '校验值'):
                stock.fetch(stock.candidate(page()), self.root, ['fish'])
            proc.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_reject_unknown_host_or_wrong_magic_bytes(self):
        with patch.object(stock.http.client, 'HTTPSConnection') as connection:
            with self.assertRaises(ValueError):
                stock.request('other.test', '/', 5)
            connection.assert_not_called()
        file = self.root / 'photo.jpg'
        file.write_bytes(b'not an image')
        with patch.object(stock.subprocess, 'run') as proc:
            with self.assertRaisesRegex(ValueError, '文件头'):
                stock.process(file, stock.candidate(page()))
            proc.assert_not_called()

    def test_cli_fetch_by_title_keeps_tags_local(self):
        stock.runtime_env.activate()
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
            self.skipTest('FFmpeg unavailable')
        source = self.root / 'Fish.jpg'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=96x64',
                        '-frames:v', '1', str(source)], check=True)
        data = source.read_bytes()
        sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()

        def response(host, path, size, dest=None):
            self.assertNotIn('my_local_label', path)
            if host == stock.API:
                self.assertIn('titles=File%3AFish.jpg', path)
                return dict(query=dict(pages=[page(size=len(data), sha1=sha1)]))
            self.assertEqual(host, stock.HOST)
            self.assertEqual(size, len(data))
            dest.write_bytes(data)
            return sha1

        folder = self.root / 'out'
        with patch.object(stock, 'request', side_effect=response), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stock.main(['fetch', '--file', 'Fish.jpg', '-o', str(folder),
                                         '--tags', 'my_local_label']), 0)
        photo, = folder.glob('*.jpg')
        self.assertEqual(photo.read_bytes(), data)
        note = json.loads(photo.with_suffix('.jpg.json').read_text(encoding='utf-8'))
        self.assertEqual(note['tags'], ['my_local_label'])
        self.assertEqual(note['source_sha1'], sha1)
        self.assertEqual(note['sha256'], hashlib.sha256(data).hexdigest())

    def test_offline_video_import_strips_audio_and_binds_digest_to_output(self):
        stock.runtime_env.activate()
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
            self.skipTest('FFmpeg unavailable')
        encoders = subprocess.check_output(['ffmpeg', '-hide_banner', '-encoders'])
        if not all(codec in encoders for codec in (b'libvpx-vp9', b'libopus')):
            self.skipTest('WebM fixture encoders unavailable')
        source = self.root / 'source.webm'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=96x64:duration=0.5',
                        '-f', 'lavfi', '-i', 'sine=duration=0.5', '-c:v', 'libvpx-vp9',
                        '-c:a', 'libopus', str(source)], check=True)
        item = stock.candidate(page())
        item.update(kind='footage', mime='video/webm', title='Fish.webm')

        def download(host, path, size, dest):
            shutil.copyfile(source, dest)
            return item['sha1']

        folder = self.root / 'out'
        with patch.object(stock, 'request', side_effect=download), contextlib.redirect_stdout(io.StringIO()):
            stock.fetch(item, folder, ['金鱼'])
            with self.assertRaises(ValueError):
                stock.fetch(item, folder, ['金鱼'])
        clip, = folder.glob('*.mp4')
        note = json.loads(clip.with_suffix('.mp4.json').read_text(encoding='utf-8'))
        self.assertIs(note['reviewed'], False)
        self.assertEqual(note['sha256'], hashlib.sha256(clip.read_bytes()).hexdigest())
        self.assertEqual(note['tags'], ['金鱼'])
        streams = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type',
                                           '-of', 'csv=p=0', str(clip)])
        self.assertEqual(streams.strip(), b'video')


if __name__ == '__main__':
    unittest.main()
