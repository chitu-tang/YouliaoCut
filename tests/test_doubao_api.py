"""Offline protocol checks. A fake HTTPS connection is installed before each test."""
import base64
from io import BytesIO
import json
import unittest
from unittest.mock import patch

import doubao_api as seed

TEST_KEY = "SAMPLE-NOT-A-REAL-KEY"
RAW = "example-not-for-display"
START = {"event": "ready", "session_id": "discard"}
FINAL = {"event": "final", "is_final": True, "reason": "TTS_STREAM_FINAL_REASON_CLOSED"}
PAYLOAD = b"ID3mock"  # container prefix, not playable audio


def chunk(data):
    return {"event": "audio", "audio": base64.b64encode(data).decode("ascii")}


def wire(*events):
    return b"\r\n".join(json.dumps(e, ensure_ascii=False).encode() for e in events)


class Offline(unittest.TestCase):
    def setUp(self):
        guard = patch.object(seed.http.client, "HTTPSConnection", autospec=True)
        self.factory = guard.start()
        self.addCleanup(guard.stop)
        self.client = self.factory.return_value

    def send(self, data, status=200, idx=0):
        response = BytesIO(data)
        response.status = status
        self.client.getresponse.return_value = response
        return seed.synthesize("甲。", seed._VOICES[idx], TEST_KEY)

    def test_request_and_protocol(self):
        word = {"word": "甲", "startTime": 0.14, "endTime": 0.475}
        a = {"event": "alignment", "text": "甲。", "words": [word]}
        line = dict(a, session_id=RAW, words=[dict(word, extra="discard")])
        actual = self.send(wire(START, chunk(PAYLOAD[:2]), line, chunk(PAYLOAD[2:]), FINAL))
        self.assertEqual(actual, (PAYLOAD, [a]))
        self.factory.assert_called_once_with("voice.cn-beijing.volces.com", timeout=60)
        self.client.request.assert_called_once()
        method, path, body, headers = self.client.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/v3/text-to-speech/" +
                                          seed._VOICES[0] + "/streaming"))
        self.assertEqual(headers["X-Api-Key"], TEST_KEY)
        self.assertNotIn(TEST_KEY.encode(), body)
        self.assertEqual(json.loads(body), {
            "text": "甲。", "model_id": "doubao-seed-tts-3.0",
            "enable_subtitle": True, "output_format": {"format": "mp3", "sample_rate": 24000},
        })
        self.client.close.assert_called_once()

    def test_without_subtitles(self):
        self.assertEqual(self.send(b"\n" + wire(START, chunk(PAYLOAD), FINAL), idx=1),
                         (PAYLOAD, []))

    def test_no_redirect_or_retry(self):
        for status in [301, 302, 307, 308, 400, 401, 403, 429, 500]:
            self.client.reset_mock()
            with self.assertRaises(seed.SeedError) as exc:
                self.send(RAW.encode(), status)
            self.assertNotIn(RAW, str(exc.exception))
            self.client.request.assert_called_once()
            self.client.close.assert_called_once()

    def test_refuse_invalid_arguments_before_connect(self):
        v = seed._VOICES[0]
        for args in [(" ", v, TEST_KEY), ("甲"*10001, v, TEST_KEY),
                     ("甲", "../", TEST_KEY), ("甲", v, "x\nextra"), ("甲", v, "")]:
            with self.assertRaises(seed.SeedError):
                seed.synthesize(*args)
        self.factory.assert_not_called()

    def test_reject_incomplete_or_invalid_data(self):
        for data in [
            wire(START, chunk(PAYLOAD)), wire(START, FINAL),
            wire(START, chunk(b"xxxx"), FINAL), wire(START, chunk(PAYLOAD), dict(FINAL, is_final=1)),
            wire(START, chunk(PAYLOAD), dict(FINAL, reason="error")),
            wire(START, {"event": "audio", "audio": "!"}, FINAL),
            wire(START, {"event": "alignment", "words": [
                {"word": "甲", "startTime": 1, "endTime": 0}]}),
            wire(START, {"event": "error", "error": {"message": RAW}}),
            wire(chunk(PAYLOAD), FINAL), wire(START, START, FINAL), b"{invalid", b"\xff\x00",
        ]:
            with self.assertRaises(seed.SeedError) as exc:
                self.send(data)
            self.assertNotIn(RAW, str(exc.exception))
            self.assertNotIn(TEST_KEY, str(exc.exception))

    def test_invalid_optional_timing_keeps_complete_audio(self):
        valid = {"event": "alignment", "words": [
            {"word": "甲", "startTime": 0.0, "endTime": 0.3}]}
        invalid = {"event": "alignment", "words": [
            {"word": "乙", "startTime": 1, "endTime": 0}]}
        result = self.send(wire(START, valid, invalid, chunk(PAYLOAD), valid, FINAL))
        self.assertEqual(result, (PAYLOAD, []))
        self.client.request.assert_called_once()

    def test_limits(self):
        for limit in ("_LINE_LIMIT", "_BODY_LIMIT", "_MP3_LIMIT"):
            with patch.object(seed, limit, 2), self.assertRaises(seed.SeedError):
                self.send(wire(START, chunk(PAYLOAD), FINAL))

    def test_connection_error(self):
        self.client.request.side_effect = TimeoutError(TEST_KEY)
        with self.assertRaises(seed.SeedError) as exc:
            self.send(b"")
        self.assertNotIn(TEST_KEY, str(exc.exception))
        self.client.request.assert_called_once()
        self.client.close.assert_called_once()

    def test_status_guide(self):
        for n,hint in [(401,'密钥'),(402,'额度'),(403,'开通管理'),(429,'频繁')]:
            with self.assertRaises(seed.SeedError) as exc:
                self.send(wire({'error':{'code':TEST_KEY, 'message':RAW}}),n)
            msg=str(exc.exception)
            self.assertIn(str(n),msg)
            self.assertIn(hint,msg)
            self.assertNotIn(TEST_KEY,msg)
            self.assertNotIn(RAW,msg)
        with self.assertRaisesRegex(seed.SeedError,'model_access_denied.*开通管理'):
            self.send(wire(START,{'event':'error','error':{'code':'model_access_denied'}}))

    def test_generic_forbidden_log(self):
        rid='c6306737-c19f-439e-85b2-701a11bec593'
        event={'event':'error','error':{'code':'forbidden','request_id':rid,'message':'project '+TEST_KEY+' '+RAW}}
        with self.assertRaises(seed.SeedError) as err:
            self.send(json.dumps(event,indent=2).encode(),403)
        msg=str(err.exception)
        self.assertIn(rid,msg)
        self.assertIn('提及项目',msg)
        self.assertIn(self.client.request.call_args.args[3]['X-Request-Id'],msg)
        self.assertNotIn(TEST_KEY,msg)
        self.assertNotIn(RAW,msg)
        self.client.request.assert_called_once()

    def test_cannot_log_echoed_api_key_or_text(self):
        uuid_secret='8f57288c-39d8-47f3-bf5c-539603772f74'
        for rid in (uuid_secret, TEST_KEY, 'invalid\n'+RAW):
            err={'error':{'code':'forbidden','request_id':rid,'message':rid}}
            self.assertNotIn(rid,str(seed._failure(403,err,uuid_secret)))

    def test_voice_vs_model(self):
        for code,label in [('voice_access_denied','所选音色'),('model_access_denied','所选模型')]:
            with self.assertRaisesRegex(seed.SeedError,label):
                self.send(wire({'error':{'code':code}}),403)


if __name__ == "__main__":
    unittest.main()
