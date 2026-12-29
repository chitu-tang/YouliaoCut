"""Decode a whole Doubao shot once. Subtitle edits never split or retune its audio."""
from __future__ import annotations

import subprocess

import numpy as np

from director import _plain
from review_sound import _levels
from voice_model import RATE


def _decode(mp3):
    # Only a bounded MP3 stream over stdin, never paths or embedded media URLs.
    if not isinstance(mp3, bytes) or not 0 < len(mp3) <= 20 * 1024 * 1024:
        raise ValueError('豆包单镜音频为空或过大')
    try:
        raw = subprocess.run([
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
            '-f', 'mp3', '-i', 'pipe:0', '-map', '0:a:0', '-t', '180', '-ac', '1',
            '-ar', str(RATE), '-f', 's16le', 'pipe:1',
        ], input=mp3, capture_output=True, timeout=45, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        raise ValueError('豆包音频解码失败，请检查 FFmpeg 和原始 MP3') from None
    if not RATE * .12 <= len(raw) // 2 < RATE * 180:
        raise ValueError('豆包单镜配音时长异常')
    return np.frombuffer(raw, dtype='<i2')


def _word_marks(events, script, cuts, duration):
    """The HTTP alignment word times are in seconds relative to this take.

    https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh
    Compare the full utterance before using any offsets. Number normalisation,
    missing words and clocks reset between events can otherwise shift later cues.
    """
    if not isinstance(events, list):
        return None
    cursor = 0
    points = {}
    previous = 0.
    for row in events:
        if not isinstance(row, dict) or not isinstance(row.get('words'), list):
            return None
        for word in row['words']:
            if not isinstance(word, dict) or not isinstance(word.get('word'), str):
                return None
            part = _plain(word['word'])
            if not part:
                continue
            start, end = word.get('startTime'), word.get('endTime')
            if (not script.startswith(part, cursor)
                    or not all(type(t) in (int, float) and 0 <= t <= duration + .08 for t in (start, end))
                    or start < previous - .001 or start >= end):
                return None
            previous = end
            for j in range(len(part)):
                points[cursor + j] = (start + (end - start) * j / len(part), j > 0)
            cursor += len(part)
    if cursor != len(script):
        return None
    # Use the same gentle lead as the local engine. Only estimate within a
    # multi-character word when a caption actually splits that word.
    marks = [0.] + [round(points[k][0] - .04, 6) for k in cuts]
    if any(b - a < .01 for a, b in zip(marks, marks[1:] + [duration])):
        return None
    return marks, 'interpolated' if any(points[k][1] for k in cuts) else 'word'


def _estimate(level, cuts, length, duration):
    # Measure progress in voiced 10 ms blocks, excluding quiet passages from
    # the reading rate. Prefer the beginning of the next audible phrase.
    active = np.flatnonzero(level['env'] > 2 * level['quiet'])
    # Score gaps on the spoken clock. A long silence must not make the next
    # onset look remote just because the proportional point fell before it.
    gaps = [(int(j+1), float(active[j+1]/100.), int(active[j+1]-active[j]))
            for j in np.flatnonzero(np.diff(active) >= 10)]
    margin = min(.28, duration / (2 * (len(cuts) + 1)))
    if margin < .01:
        raise ValueError('豆包音频过短，无法区分各条字幕')
    marks = [0.]
    for i, k in enumerate(cuts):
        pos = round((len(active) - 1) * k / length)
        ideal = float(active[pos]) / 100.
        low = marks[-1] + margin
        high = duration - (len(cuts) - i) * margin
        nearby = [(abs(j-pos) - min(gap, 50)*.12, t)
                  for j,t,gap in gaps if abs(j-pos)<=min(38,.14*len(active))
                  and abs(t-ideal)<=1.25 and low <= t-.04 <= high]
        onset = min(nearby, default=(0,ideal))[1]
        marks.append(round(float(max(low, min(high, onset - .04))), 6))
    return marks


def perform(mp3: bytes, alignment: list, item: dict, speaker: str, voice_id: str):
    """Return unmodified mono s16le samples and shot-relative delivery metadata."""
    take = _decode(mp3)
    level = _levels(take, RATE)
    if not level or level['active'] < 3:
        raise ValueError('豆包音频未检出有效人声')
    duration = len(take) / RATE
    text = ''.join(g['text'] for g in item['groups'])
    script = _plain(text)
    cuts = [len(_plain(text[:pos])) for pos in item['starts'][1:]]
    if not script or any(a >= b for a, b in zip([0] + cuts, cuts + [len(script)])):
        raise ValueError('豆包字幕分段与采用稿不符')
    notes = list(item['warnings'])
    if cuts:
        aligned = _word_marks(alignment, script, cuts, duration)
        if aligned is None:
            marks = _estimate(level, cuts, len(script), duration)
            status = 'estimated'
            notes.append('豆包字词时间戳缺失或与采用稿、音频不符，已按发声时长和停顿估算字幕，请复听。')
        else:
            marks, status = aligned
            if status == 'interpolated':
                notes.append('部分字幕从词中间开始，已按该词的起止时间等分估算，请复听。')
    else:
        marks, status = [0.], 'single'
    phrase = dict(text=text, start=0., end=round(duration, 6), tone='自然连读',
                  speed=1., pitch=0., gain=0., focus='', pause_ms=0)
    return take, dict(engine='豆包语音 3.0', speaker=speaker, voice_id=voice_id,
                      sid=None, style='自然', phrases=[phrase], marks=marks,
                      alignment=status, warnings=notes,
                      reason='整镜自然连读，保留原始呼吸与停顿。未对单句另加变速、变调或重音。')
