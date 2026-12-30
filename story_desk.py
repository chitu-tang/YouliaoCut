"""Offline whole-take player. Show measured pauses alongside picture cuts."""
import json
from pathlib import Path
import wave

import numpy as np

from listening_desk import _inline, _local


def _waveform(folder, seconds):
    path = _local(folder, 'build/narration.wav')
    if not path:
        raise ValueError('缺少连读干声 build/narration.wav')
    with wave.open(str(path), 'rb') as w:
        n, rate = w.getnframes(), w.getframerate()
        if (w.getnchannels(), w.getsampwidth(), rate) != (1, 2, 24000) or not 0 < n <= 600*rate:
            raise ValueError('连读干声应为本包输出的单声道 24 kHz PCM16')
        raw = w.readframes(n)
    if len(raw) != 2*n or abs(n/rate-seconds) > .001:
        raise ValueError('连读干声与画面总时长不符')
    # Keep only a visual envelope in the page. Always play from the original WAV.
    pcm = np.frombuffer(raw, dtype='<i2').astype(np.int32)
    cuts = np.arange(min(n, 1800))*n//min(n, 1800)
    return np.maximum.reduceat(np.abs(pcm), cuts).tolist()


def _regular(rows):
    """Mark runs of similar gaps, never counting absent or near-zero readings."""
    indices = set()
    for i in range(len(rows)-3):
        values = [r.get('gap_ms') for r in rows[i:i+3]]
        if all(v is not None and v >= 140 for v in values) and max(values)-min(values) <= 60:
            indices.update(range(i, i+3))
    return sorted(indices)


def write(folder, info, preview):
    folder = Path(folder).resolve()
    def read(name):
        path = _local(folder, name)
        if not path:
            raise ValueError('连读台缺少本工程的 '+name)
        return json.loads(path.read_text(encoding='utf-8'))

    story = read('连读记录.json')
    review = read('voice-review.json')
    listen = read('审听记录.json')['shots'] if _local(folder, '审听记录.json') else []
    scenes, fps = info['scenes'], info['fps']
    if not scenes or len(story['shots']) != len(scenes) or len(review['shots']) != len(scenes):
        raise ValueError('连读记录、复听记录和画面镜数不一致')
    rows = []
    keys = ('shot', 'text', 'emotion', 'delivery', 'onset', 'offset', 'gap_ms', 'gap_source', 'level_gap_ms', 'gap_start', 'gap_end', 'units_per_second')
    for i, (shot, row, scene) in enumerate(zip(story['shots'], review['shots'], scenes)):
        tm = scene['timing']
        first, last = tm['start_frame'], tm['end_frame']
        if (shot['shot'] != i+1 or row['shot'] != i+1 or first != shot['first'] or
                last != shot['last'] or first != (rows[-1]['last'] if rows else 0) or
                first >= last or row['text'] != scene['text']):
            raise ValueError('连读记录与成片切点、旁白不符')
        notes = [f['message'] for f in row['flags']]
        if len(listen) == len(scenes) and listen[i].get('text') == row['text']:
            notes += [f['reason'] for f in listen[i].get('remaining', [])]
        notes += shot.get('warnings', [])
        # Final subtitle boundaries may differ from the initial word time mapping.
        cues = [dict(at=c['start'], text=c['text']) for c in scene['cues']]
        anchors = shot.get('cue_anchors', [])
        if len(anchors) == len(cues):
            for cue, t in zip(cues, anchors):
                cue['anchor'] = t
        item = {k: row[k] for k in keys if k in row}
        item.update(start=first/fps, end=last/fps, first=first, last=last, cues=cues,
                    alignment=shot['alignment'], notes=list(dict.fromkeys(notes)))
        rows.append(item)

    polished = bool(story.get('polished'))
    seconds = rows[-1]['end']
    data = dict(title=info['title'], engine=review['engine'], speaker=story['speaker'],
                source=story['source'], polished=polished, preview=bool(preview), seconds=seconds,
                instruction=story['direction']['instruction'], speed=story['direction']['speed'],
                film=not preview and bool(_local(folder, 'build/film.mp4')),
                regular=_regular(rows), peaks=_waveform(folder, seconds), shots=rows)
    links = ('停连台.html', '审听台.html', '复听台.html', '配音凭证.json', '连读记录.json')
    nav = ''.join(f'<a href="{s}">{Path(s).stem}</a>' for s in links if _local(folder, s))
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    page = template.replace('__NAV__', nav).replace('__DATA__', _inline(data))
    (folder/'连读台.html').write_text(page, encoding='utf-8')
