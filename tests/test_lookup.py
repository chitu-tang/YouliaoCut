"""Crossref contract tests with no network."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lookup


def response(items):
    return json.dumps({'status': 'ok', 'message': {'items': items}}).encode()


class LookupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.src = Path(temp.name) / 'queries.json'
        self.dst = Path(temp.name) / 'leads.json'
        mock = patch.object(lookup.http.client, 'HTTPSConnection')
        self.connect = mock.start()
        self.addCleanup(mock.stop)
        self.connection = self.connect.return_value
        self.reply = self.connection.getresponse.return_value
        self.reply.status = 200
        self.reply.read.return_value = response([])

    def cli(self, terms):
        self.src.write_text(json.dumps(terms), encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return lookup.main(['--input', str(self.src), '--out', str(self.dst)])

    def test_only_public_terms_when_called(self):
        item = {'DOI': '10.1234/test#2', 'title': ['例题'], 'publisher': '刊社',
                'issued': {'date-parts': [[2024, 5]]}, 'abstract': 'omitted'}
        self.reply.read.return_value = response([item] * 7)
        self.assertEqual(self.cli(['昼夜时长', '昼夜时长']), 0)
        self.connect.assert_called_once_with('api.crossref.org', timeout=15)
        self.connection.request.assert_called_once()
        method, target = self.connection.request.call_args.args
        self.assertEqual((method, urlsplit(target).path), ('GET', '/works'))
        params = parse_qs(urlsplit(target).query)
        self.assertEqual(params['query.bibliographic'], ['昼夜时长'])
        self.assertEqual(params['rows'], ['5'])
        self.assertNotIn('mailto', params)
        self.reply.read.assert_called_once_with(lookup.MAX_BYTES + 1)
        data = json.loads(self.dst.read_text(encoding='utf-8'))
        self.assertIn('未阅读原文', data['notice'])
        row = data['results'][0]
        self.assertEqual(row['query'], '昼夜时长')
        self.assertEqual(len(row['items']), 5)
        self.assertEqual(row['items'][0], {'doi': '10.1234/test#2', 'title': '例题',
                         'url': 'https://doi.org/10.1234/test%232', 'publisher': '刊社', 'date': '2024-05'})

    def test_reject_invalid_inputs_before_sending_even_first_term(self):
        for terms in [[], {}, ['ok'] * 5, ['ok', None], ['ok', 'x' * 97],
                      ['hello@invalid.example'], ['sk-testkey'], ['https://example.org'],
                      ['+1 987 654 3210'], ['电话号码 13800001234'], ['/home/test/file']]:
            with self.subTest(terms=terms):
                self.assertEqual(self.cli(terms), 1)
                self.assertFalse(self.dst.exists())
        self.connect.assert_not_called()

    def test_existing_output_preserved_offline(self):
        self.dst.write_bytes(b'old')
        self.assertEqual(self.cli(['day length']), 1)
        self.assertEqual(self.dst.read_bytes(), b'old')
        self.connect.assert_not_called()

    def test_no_retry_or_redirect(self):
        for status in (301, 307, 429, 502):
            self.connect.reset_mock()
            self.reply.status = status
            self.assertEqual(self.cli(['day length']), 1)
            self.assertFalse(self.dst.exists())
            self.connect.assert_called_once()
            self.connection.request.assert_called_once()
            self.connection.close.assert_called_once()
            self.reply.read.assert_not_called()

    def test_bad_response_has_no_evidence(self):
        for body in (b'{}', b'bad', b' ' * (lookup.MAX_BYTES + 1), b'{"status":"ok"}'):
            self.reply.read.return_value = body
            self.assertEqual(self.cli(['day length']), 1)
            self.assertFalse(self.dst.exists())
        self.reply.read.side_effect = TimeoutError('timeout')
        self.assertEqual(self.cli(['day length']), 1)
        self.assertFalse(self.dst.exists())

    def test_skip_incomplete_items_without_inventing_dates(self):
        data = response([None, {}, {'title': ['no identifier']},
                         {'title': ['paper'], 'DOI': '10.1234/test'}])
        leads = lookup.parse(data)
        self.assertEqual(len(leads), 1)
        self.assertIsNone(leads[0]['date'])
        self.assertIsNone(leads[0]['publisher'])
