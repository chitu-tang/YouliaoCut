"""Public-source checker tests use local fixtures and fake sockets only."""
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sourcecheck as sc

URL = 'https://example.org/paper'
TEXT = 'The “sample” size was 1,234.'
HTML = ('<title>Report &amp; appendix</title><nav>irrelevant navigation</nav>'
        '<script>secret script text</script><style>secret style text</style>'
        '<p>The &quot;sample&quot; <b>size</b> was\n 1,234.</p>').encode()


def target(ip):
    return (socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM,
            socket.IPPROTO_TCP, '', (ip, 443))


def connection(raw=HTML, status=200, content_type='text/html', **headers):
    conn = MagicMock()
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = status
    response.headers = Message()
    response.headers['Content-Type'] = content_type
    response.getheader.side_effect = headers.get
    response.read1.side_effect = BytesIO(raw).read1
    response.length = 0
    return conn


class Sources(unittest.TestCase):
    def setUp(self):
        # No accidental DNS calls even if a validation test fails.
        dns = patch.object(sc.socket, 'getaddrinfo', side_effect=AssertionError('offline'))
        dns.start()
        self.addCleanup(dns.stop)

    def test_invalid_targets(self):
        for url in ['http://example.org', 'file:///abc', 'https://u:p@example.org',
                    'https://example.org:443', 'https://localhost', 'https://host.local',
                    'https://127.0.0.1', 'https://[::1]/', 'https://example.org/\r\n',
                    'https://user%40example.org/paper', 'https://example.org\\@foo.org']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                sc.receipt(url, TEXT)

    def test_nonpublic_addresses_rejected_even_in_mixed_dns(self):
        for ip in ('127.0.0.1', '10.1.2.3', '169.254.169.254', '224.1.2.3', '100.64.0.1',
                   '::1', 'fe80::3', 'fc00::1', 'ff02::1', '::ffff:127.0.0.1'):
            with self.subTest(ip=ip), patch.object(sc.socket, 'getaddrinfo',
                    return_value=[target('1.1.1.1'), target(ip)]), patch.object(sc.socket, 'socket') as dial:
                with self.assertRaisesRegex(ValueError, '非公开地址'):
                    sc.receipt(URL, TEXT)
                dial.assert_not_called()

    def test_address_pinned_certificate_bound_to_name(self):
        with patch.object(sc.socket, 'getaddrinfo', return_value=[target('1.1.1.1')]) as dns, \
             patch.object(sc.socket, 'socket') as sock, \
             patch.object(sc.ssl, 'create_default_context') as ctx, \
             patch.object(sc.http.client, 'HTTPSConnection'):
            conn = sc._connect('example.org')
            dns.assert_called_once()
            dial = sock.return_value.__enter__.return_value
            dial.connect.assert_called_once_with(('1.1.1.1', 443))
            ctx.return_value.wrap_socket.assert_called_once_with(dial, server_hostname='example.org')
            self.assertIs(conn.auto_open, False)

    def test_redirects_and_record(self):
        first = connection(status=302, Location='/actual#chapter')
        second = connection()
        with patch.object(sc, '_connect', side_effect=[first, second]):
            record = sc.receipt(URL, TEXT)
        self.assertEqual(record['url'], URL)
        self.assertEqual(record['final_url'], 'https://example.org/actual#chapter')
        self.assertEqual(record['sha256'], sha256(HTML).hexdigest())
        self.assertEqual(record['quote'], TEXT)
        self.assertEqual(record['title'], 'Report & appendix')
        self.assertRegex(record['accessed'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertEqual(second.request.call_args.args, ('GET', '/actual'))
        self.assertNotIn('script', json.dumps(record))

    def test_redirects_blocked(self):
        for location in ('http://example.org', 'https://localhost/', 'https://10.2.3.4/'):
            with patch.object(sc, '_connect', return_value=connection(status=302, Location=location)) as get:
                with self.assertRaises(ValueError):
                    sc.receipt(URL, TEXT)
                get.assert_called_once()
        with patch.object(sc, '_connect', return_value=connection(status=301, Location=URL)) as get:
            with self.assertRaisesRegex(ValueError, '重定向次数'):
                sc.receipt(URL, TEXT)
            self.assertEqual(get.call_count, sc.REDIRECTS + 1)

    def test_hidden_content_and_wrong_numbers(self):
        for quote in ('secret script text', 'secret style text', 'irrelevant navigation',
                      'Report & appendix', TEXT.replace('1,234', '1,235')):
            with self.subTest(quote=quote), patch.object(sc, '_connect', return_value=connection()):
                with self.assertRaisesRegex(ValueError, '未在网页正文匹配'):
                    sc.receipt(URL, quote)

    def test_http_and_size_errors(self):
        for conn in (connection(status=404), connection(content_type='application/pdf'),
                     connection(**{'Content-Encoding': 'gzip'}), connection(b'x'*1000)):
            with patch.object(sc, '_connect', return_value=conn), patch.object(sc, 'MAX_SIZE', 500):
                with self.assertRaises(ValueError):
                    sc.receipt(URL, TEXT)

    def test_bounds_before_fetch(self):
        with patch.object(sc, '_fetch') as fetch:
            for quote in ('too', ' ' * 8, 'ab ' * 26, '甲' * 221, None):
                with self.assertRaises(ValueError):
                    sc.receipt(URL, quote)
            fetch.assert_not_called()

    def test_json_cli(self):
        quote = '原始调查列出了样本范围。'
        with tempfile.TemporaryDirectory() as d, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            request = Path(d) / 'input.json'
            output = Path(d) / 'receipt.json'
            args = ['--input', str(request), '--out', str(output)]
            request.write_text(json.dumps({'url': URL, 'quote': quote}), encoding='utf-8')
            with patch.object(sc, '_connect', return_value=connection()):
                with self.assertRaises(SystemExit):
                    sc.main(args)
            self.assertFalse(output.exists())
            with patch.object(sc, '_connect', return_value=connection(
                    quote.encode('gb18030'), content_type='text/plain; charset=GBK')):
                self.assertEqual(sc.main(args), 0)
            self.assertEqual(json.loads(output.read_text(encoding='utf-8'))['quote'], quote)
            with self.assertRaises(SystemExit):
                sc.main(args)  # Cannot overwrite a prior successful receipt.

    def test_snapshot_never_fetches_or_attributes_origin(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(StringIO()) as log, \
                patch.object(sc, '_fetch', side_effect=AssertionError('no web access')):
            page = Path(d) / 'copy.html'
            output = Path(d) / 'receipt.json'
            page.write_bytes(HTML)
            self.assertEqual(sc.main(['--url', URL, '--quote', TEXT, '--snapshot', str(page),
                                      '--out', str(output)]), 0)
            result = json.loads(output.read_text(encoding='utf-8'))
            self.assertIs(result['snapshot'], True)
            self.assertEqual(result['final_url'], URL)
            self.assertEqual(result['sha256'], sha256(HTML).hexdigest())
            self.assertNotIn(str(page), output.read_text(encoding='utf-8'))
            self.assertIn('无法验证来源', log.getvalue())
            with self.assertRaisesRegex(ValueError, '未在网页正文匹配'):
                sc.receipt(URL, 'secret script text', page)
            text = Path(d) / 'copy.txt'
            text.write_text('短原文中\n存在换行', encoding='utf-8-sig')
            self.assertTrue(sc.receipt(URL, '短原文中 存在换行', text)['snapshot'])

    def test_snapshot_refuses_invalid_files(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / 'copy.txt'
            page.write_bytes(b'\xff' + HTML)
            with self.assertRaises(UnicodeError):
                sc.receipt(URL, TEXT, page)
            page.write_bytes(HTML)
            with patch.object(sc, 'MAX_SIZE', 4), self.assertRaises(ValueError):
                sc.receipt(URL, TEXT, page)
            link = Path(d) / 'link.html'
            try:
                link.symlink_to(page)
            except OSError:
                self.skipTest('symlinks unavailable')
            with self.assertRaisesRegex(ValueError, '符号链接'):
                sc.receipt(URL, TEXT, link)


if __name__ == '__main__':
    unittest.main()
