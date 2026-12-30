"""Build an offline listening desk for two timelines of the same performance."""
import json
from pathlib import Path
import wave

import numpy as np

from listening_desk import _inline, _local


def _envelope(folder, name, samples, rate, frame=1):
    path = _local(folder, name)
    if not path:
        raise ValueError('停连台缺少工程内的 ' + name)
    with wave.open(str(path), 'rb') as source:
        n = source.getnframes()
        if (source.getnchannels() != 1 or source.getsampwidth() != 2 or
                source.getframerate() != rate or not 0 < samples <= n <= 600*rate or
                n-samples >= frame):
            raise ValueError('停连记录与音轨格式或时长不符')
        raw = source.readframes(n)
    if len(raw) != 2*n or any(raw[2*samples:]):
        raise ValueError('停连音轨不完整或帧尾含有声音')
    # Same vertical scale on both tracks. Only a 10 ms peak envelope goes into
    # the page. Avoid abs(-32768) overflow, and do not draw final frame padding.
    pcm = np.frombuffer(raw, dtype='<i2', count=samples).astype(np.int32)
    peaks = np.maximum.reduceat(np.abs(pcm), np.arange(0, samples, rate//100))
    return np.rint(np.sqrt(peaks/32768)*255).astype(np.uint8).tobytes().hex()


def write(folder, info, preview):
    folder = Path(folder).resolve()
    path = _local(folder, '停连记录.json')
    if not path:
        raise ValueError('停连台缺少本工程的停连记录')
    record = json.loads(path.read_bytes())
    rate, fps = record['rate'], info['fps']
    if rate != 24000 or fps not in (24, 25, 30):
        raise ValueError('停连音轨采样率或帧率不符')
    before, after = record['original_samples'], record['edited_samples']
    original = _envelope(folder, '原声.wav', before, rate)
    edited = _envelope(folder, 'build/narration.wav', after, rate, rate//fps)
    cursor = total = 0
    for a, b in record['cuts']:
        if not (type(a) is int and type(b) is int and cursor <= a < b <= before):
            raise ValueError('停连剪口重叠或超出原声范围')
        cursor = b
        total += b-a
    if before-total != after:
        raise ValueError('停连剪口与音轨总时长不符')

    fields = ('left', 'right', 'shot', 'next_shot', 'kind', 'action', 'reason',
              'before_ms', 'after_ms', 'start', 'end', 'edited_start', 'edited_end', 'breath')
    rows = [{k: r.get(k) for k in fields} for r in record['pauses']]
    data = dict(title=info['title'], preview=bool(preview), pauses=rows,
                film=not preview and bool(_local(folder, 'build/film.mp4')),
                durations=[before/rate, after/rate], waves=[original, edited],
                cuts=[[a/rate, b/rate] for a, b in record['cuts']],
                removed_ms=record['removed_ms'], warnings=record['warnings'],
                verified=record['verified'], new_api=record['new_api'])
    links = ('连读台.html', '审听台.html', '停连记录.json')
    nav = ''.join(f'<a href="{s}">{Path(s).stem}</a>' for s in links if _local(folder, s))
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    page = template.replace('__NAV__', nav).replace('__DATA__', _inline(data))
    (folder/'停连台.html').write_text(page, encoding='utf-8')
