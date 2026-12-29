"""Doubao Seed TTS 3.0 HTTP streaming client for YouliaoCut.

Protocol: https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh
One call submits one script. No redirects, retries, file I/O or key storage.
"""
import base64
import http.client
import json
import math
import re
import time
import uuid
from urllib.parse import quote

_HOST = "voice.cn-beijing.volces.com"
_VOICES = (
    "multi_female_wenroushunv_v3_uranus_bigtts",
    "multi_male_youyoujunzi_v3_uranus_bigtts",
)
_LINE_LIMIT = 2 * 1024 * 1024
_BODY_LIMIT = 32 * 1024 * 1024
_MP3_LIMIT = 20 * 1024 * 1024
_CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"


class SeedError(RuntimeError):
    """A short diagnostic safe to display, with no server payload."""

_HELP = {
    400: "请求参数不符合接口要求，请保留诊断信息，先不要重发。",
    401: "密钥验证失败。请核对同一项目的豆包语音 API Key，勿用 APP ID。",
    402: "可用额度不足，请查看控制台的额度和计费方式。",
    403: "此次 API 操作被拒绝。先核对密钥所属项目和「开发者 → 开通管理」中开通语音合成 3.0 的项目是否相同。仅凭 403 不能确定是音色问题。",
    404: "语音服务找不到指定的模型或音色。请核对当前接口和音色列表。",
    429: "请求过于频繁或并发过多，请先核实之前的请求状态。",
    500: "语音服务内部异常，请先核对控制台的用量。",
}
_CODES = {
    400: "invalid_parameters missing_required_field invalid_voice_id invalid_voice_settings unsupported_model text_too_long empty_text invalid_text invalid_output_format bad_request malformed_json invalid_content_type request_too_large",
    401: "invalid_api_key missing_api_key invalid_authorization_header unauthorized",
    402: "insufficient_credits",
    403: "forbidden insufficient_permissions voice_access_denied model_access_denied",
    404: "voice_not_found model_not_found pronunciation_dictionary_not_found",
    429: "rate_limit_exceeded concurrent_limit_exceeded",
    500: "internal_error",
}
_STATUS = {code: n for n, codes in _CODES.items() for code in codes.split()}

def _failure(status, event, secret=''):
    # Only translate known codes. Never echo response bodies, headers or messages.
    err = event.get('error') if isinstance(event, dict) else None
    code = err.get('code') if isinstance(err, dict) else None
    if not isinstance(code, str) or code not in _STATUS:
        code = ''
    hint = _HELP.get(_STATUS.get(code, status), "合成失败，请先核对控制台中的调用状态。")
    if code == 'voice_access_denied':
        hint = '服务明确拒绝了所选音色。请在同一项目核对该音色的 API 使用权限。'
    elif code == 'model_access_denied':
        hint = '服务明确拒绝了所选模型。请在同一项目「开发者 → 开通管理」核对语音合成 3.0。'
    elif code in ('forbidden','insufficient_permissions'):
        # Never print the free-form provider message, which could echo a key or text.
        # Classify a few useful clues without treating them as definitive causes.
        msg = err.get('message')
        if isinstance(msg,str):
            for label, terms in (
                ('标识或协议', ('watermark','agreement','水印','协议')),
                ('项目或应用', ('project','app id','appid','项目','应用')),
                ('音色', ('voice_id','voice id','speaker','音色')),
                ('模型', ('model','模型')),
                ('服务资源', ('resource','资源')),
            ):
                if any(word in msg.lower() for word in terms):
                    hint += ' 服务端提示提及'+label+'。'
                    break
    if isinstance(err,dict):
        # Keep only structured trace identifiers, never arbitrary response content.
        rid = err.get('request_id')
        if (isinstance(rid,str) and re.fullmatch(r'(?:[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}|[0-9]{14}[0-9A-Za-z]{8,60}|[0-9a-fA-F]{32})',rid)
                and not (secret and (secret in rid or rid in secret))):
            hint += '\n服务端请求编号 '+rid
    failure = SeedError(('HTTP %d ' % status if status else '流式错误 ') + (code + ' ' if code else '') + hint)
    failure.status = status
    return failure

def validate_key(api_key):
    if (not isinstance(api_key, str) or not 1 <= len(api_key) <= 4096
            or any(not 33 <= ord(ch) <= 126 for ch in api_key)
            or '*' in api_key or api_key.isdigit()):
        raise SeedError("请从豆包语音控制台复制完整的 API Key，不要粘贴掩码、APP ID 或引号。尚未发送。")


def _alignment(row):
    items = row.get("words", [])
    text = row.get("text", "")
    if not isinstance(items, list) or not isinstance(text, str):
        raise SeedError("返回的字幕段格式无效。")
    words = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("word"), str):
            raise SeedError("返回的字幕词格式无效。")
        a, b = item.get("startTime"), item.get("endTime")
        if (not all(type(t) in (int, float) and math.isfinite(t) for t in (a, b))
                or not 0 <= a <= b):
            raise SeedError("返回的字词时间戳无效。")
        words.append({"word": item["word"], "startTime": a, "endTime": b})
    return {"event": "alignment", "text": text, "words": words}


def _read(response, secret=''):
    if response.status != 200:
        try:
            event = json.loads(response.read(16384))
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            event = None
        raise _failure(response.status, event, secret)
    audio = bytearray()
    alignments = []
    alignment_invalid = False
    ready = False
    total = 0
    deadline = time.monotonic() + 180
    for _ in range(50000):
        if time.monotonic() > deadline:
            raise SeedError("接收音频超时，请先核实调用状态。")
        line = response.readline(_LINE_LIMIT + 1)
        if not line:
            break
        total += len(line)
        if len(line) > _LINE_LIMIT or total > _BODY_LIMIT:
            raise SeedError("数据量超过短音频测试限制。")
        if not line.strip():
            continue
        event = json.loads(line.decode("utf-8"))
        if not isinstance(event, dict):
            raise SeedError("响应缺少事件信息。")
        kind = event.get("event")
        if kind == "error":
            raise _failure(None, event, secret)
        if not ready and kind == "ready":
            ready = True
        elif not ready:
            raise SeedError("合成未正常开始。")
        elif kind == "audio":
            encoded = event.get("audio")
            if not isinstance(encoded, str) or not encoded:
                raise SeedError("未收到有效音频片段。")
            block = base64.b64decode(encoded, validate=True)
            if len(audio) + len(block) > _MP3_LIMIT:
                raise SeedError("音频超过短音频测试限制。")
            audio.extend(block)
        elif kind == "alignment":
            # A damaged optional timestamp must not discard a completed take.
            # Do not use partial timing data. The editor can align on pauses.
            if not alignment_invalid:
                try:
                    alignments.append(_alignment(event))
                except (SeedError, OverflowError):
                    alignments.clear()
                    alignment_invalid = True
        elif kind == "final":
            if event.get("is_final") is not True or event.get("reason") != _CLOSED:
                raise SeedError("合成提前结束，未采用不完整音频。")
            # Basic container check. Full decoding belongs to the audio pipeline.
            if len(audio) < 4 or not (
                audio.startswith(b"ID3") or (audio[0] == 255 and audio[1] & 224 == 224)
            ):
                raise SeedError("未收到可识别的 MP3 音频。")
            return bytes(audio), alignments
        else:
            raise SeedError("返回了无法识别的合成事件。")
    raise SeedError("未收到正常结束事件，请先核实调用状态。")


def synthesize(text, voice_id, api_key, *, direction=None, session_id=None, request_id=None):
    """Return MP3 bytes and a list of word alignments, possibly empty."""
    if not isinstance(text, str) or not text.strip() or len(text) > 10000:
        raise SeedError("请提供 1 到 10000 个字符的稿件。")
    if voice_id not in _VOICES:
        raise SeedError("仅支持自带的两种 3.0 预置音色。")
    validate_key(api_key)
    payload = {
        "text": text,
        "model_id": "doubao-seed-tts-3.0",
        "enable_subtitle": True,
        "output_format": {"format": "mp3", "sample_rate": 24000},
    }
    if direction is not None:
        # 3.0 expression controls are separate from spoken text. Never forward
        # the entire direction map or credentials as voice settings.
        instruction=direction.get('instruction')
        speed=direction.get('speed')
        if (not isinstance(instruction,str) or not instruction.strip() or len(instruction)>100
                or not instruction.isprintable() or type(speed) not in (int,float) or not .88<=speed<=1.12):
            raise SeedError('表演指令或语速无效。尚未发送。')
        payload.update(voice_settings=dict(instructions=[instruction],speed=speed),
                       enable_inline_tag=False,language_code='zh')
        if session_id:
            payload['session_id']=str(uuid.UUID(session_id))
    body = json.dumps(payload,allow_nan=False).encode("ascii")
    path = "/api/v3/text-to-speech/%s/streaming" % quote(voice_id, safe="")
    request_id = str(uuid.UUID(request_id)) if request_id else str(uuid.uuid4())
    try:
        # HTTPSConnection uses certificate and hostname validation by default.
        # A 3xx response is handled as an error, never a second request.
        client = http.client.HTTPSConnection(_HOST, timeout=60)
        client.set_debuglevel(0)
        try:
            client.request("POST", path, body, {
                "Content-Type": "application/json",
                "X-Api-Key": api_key,
                "X-Request-Id": request_id,
            })
            with client.getresponse() as response:
                return _read(response, api_key)
        finally:
            client.close()
    except SeedError as exc:
        exc.args = (str(exc)+'\n本次客户端请求编号 '+request_id,)
        raise
    except (OSError, http.client.HTTPException):
        raise SeedError("未能完成网络请求，状态未知。请先核对控制台，避免重复扣费。") from None
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise SeedError("语音服务返回的数据无法解析，未保存音频。") from None
