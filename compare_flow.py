"""Build a portable, offline, independently shuffled listening comparison."""
import base64
import io
import json
from pathlib import Path
import wave

RATE = 24000
PAGE = '连读盲听.html'


def _groups(n):
    pairs = [
        ('开头', 0, '第一句话结束后，下一句接得自然吗？'),
        ('中段转折', (n - 1) // 2, '前后的意思连得上吗？留给你反应的时间合适吗？'),
        ('结尾', n - 2, '最后一句的情绪和前一句接得上吗？'),
    ]
    if n <= 3:
        pairs = pairs[::2] if n == 3 else []
    groups = [dict(label=label, first=start, end=start+2, hint=hint)
              for label, start, hint in pairs]
    groups.append(dict(label='整篇', first=0, end=n, hint='先不看文字。哪一版更像有人在跟你说话？'))
    return groups


def _version(episode):
    bounds = [0]
    for part in episode.parts:
        if not part or len(part) % 2:
            raise ValueError('干声采样不完整。')
        bounds.append(bounds[-1] + len(part))
    if episode.rate != RATE or bounds[-1] > RATE * 2 * 180:
        raise ValueError('连读盲听支持 180 秒以内的 24 kHz 单声道旁白。')
    # Embed each complete PCM recording only once. Adjacent shots are
    # contiguous sample ranges, without joining silence, fades or gain.
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as dst:
        dst.setparams((1, 2, RATE, 0, 'NONE', 'NONE'))
        for part in episode.parts:
            dst.writeframesraw(part)
    wav = stream.getvalue()
    if wav[36:40] != b'data' or len(wav) != bounds[-1]+44:
        raise ValueError('盲听音频格式不符。')
    mode = '整篇连读' if episode.evidence.get('mode') == 'story' else '分镜旁白'
    label = f'{episode.tag} · {mode} · {episode.engine} · {episode.speaker}'
    return dict(label=label, bounds=bounds, wav=base64.b64encode(wav).decode('ascii'))


def write(a, b, temp):
    n = len(a.shots)
    if (not 2 <= n <= 30 or len(a.parts) != n or len(b.parts) != n or
            [x['text'] for x in a.shots] != [x['text'] for x in b.shots]):
        raise ValueError('连读盲听需要两版逐镜同稿的 2 到 30 镜旁白。')
    versions = [_version(a), _version(b)]
    data = dict(title=b.title, versions=versions, groups=_groups(n),
                identical=versions[0]['wav'] == versions[1]['wav'])
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    path = Path(temp) / PAGE
    path.write_text(template.replace('__DATA__', raw), encoding='utf-8')
    return path
