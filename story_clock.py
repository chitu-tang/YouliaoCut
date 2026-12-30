"""Place pictures on one immutable 24 kHz narration, in the take's own clock.

Word and cue anchors are absolute seconds until the final projection into
scene-local marks. Only picture boundaries are rounded to frames. No sentence
is decoded separately, shifted, resampled or padded to reach a picture cut.
"""
from __future__ import annotations

from bisect import bisect_left
import math
from typing import NamedTuple

import numpy as np

from director import _plain
from review_sound import _levels
from voice_model import RATE


class _Word(NamedTuple):
    text: str
    offset: int                 # in the normalised full script
    start: float
    end: float


def _script(items):
    """Retain only positions actually used by the selected captions."""
    if not items:
        raise ValueError('整篇旁白缺少分镜')
    parts, cuts = [], []
    pos = 0
    for item in items:
        text = ''.join(g['text'] for g in item['groups'])
        starts = item['starts']
        if (not starts or starts[0] != 0 or
                any(type(k) is not int or not 0 <= k < len(text) for k in starts)):
            raise ValueError('整篇旁白的字幕位置无效')
        plain = _plain(text)
        offsets = [len(_plain(text[:k])) for k in starts]
        if any(a >= b for a, b in zip(offsets, offsets[1:] + [len(plain)])):
            raise ValueError('整篇字幕每一行都应包含口播文字')
        cuts.append([pos + k for k in offsets])
        parts.append(plain)
        pos += len(plain)
    return ''.join(parts), cuts


def _tokens(events, text, duration):
    """Check the whole transcript against the caller's copy, ignoring punctuation.

    Never reinterpret an event-local clock as absolute or accumulate end times
    across events. Once a clock resets, preceding verified words remain usable.
    A missing word list with matching event text can still be located in the
    script. Missing timing in that span will be estimated, not invented.
    """
    tokens = [None] * len(text)
    cursor, previous = 0, 0.
    for event in events if isinstance(events, list) else ():
        if not isinstance(event, dict):
            break
        original = event.get('text')
        line = _plain(original) if isinstance(original, str) else ''
        if line and not text.startswith(line, cursor):
            break
        words = event.get('words')
        if not isinstance(words, list) or not all(
                isinstance(w, dict) and isinstance(w.get('word'), str) for w in words):
            if not line:
                break
            cursor += len(line)
            continue
        spoken = [(_plain(w['word']), w) for w in words]
        sequence = ''.join(part for part, _ in spoken)
        if line and sequence != line:
            cursor += len(line)
            continue
        if not words or not text.startswith(sequence, cursor):
            break
        for part, w in spoken:
            if not part:
                continue
            a, b = w.get('startTime'), w.get('endTime')
            if (all(type(t) in (int, float) and 0 <= t <= duration + .08 for t in (a, b))
                    and a < b):
                if a < previous - .001:
                    return tokens
                a, b = max(float(a), previous), min(float(b), duration)
                if a < b:
                    tokens[cursor:cursor+len(part)] = [_Word(part, cursor, a, b)] * len(part)
                    previous = b
            cursor += len(part)
    return tokens


def _anchors(tokens, level, duration):
    """Return one lookup function for both shot boundaries and subtitle changes."""
    active = np.flatnonzero(level['env'] > 2 * level['quiet'])
    gaps = np.flatnonzero(np.diff(active) >= 11) + 1
    known = [i for i, word in enumerate(tokens) if word is not None]

    def locate(k):
        word = tokens[k]
        if word:
            if word.offset < k:
                start = word.start + (word.end-word.start) * (k-word.offset) / len(word.text)
                return start, start, 'interpolated'
            floor = tokens[k-1].end if k and tokens[k-1] else 0.
            return word.start, floor, 'word'

        # Estimate only the unanchored interval, using voiced time rather than
        # wall time. A dramatic pause should not absorb half the missing text.
        index = bisect_left(known, k)
        left = known[index-1]+1 if index else 0
        right = known[index] if index < len(known) else len(tokens)
        low = tokens[left-1].end if left else 0.
        high = tokens[right].start if right < len(tokens) else duration
        a, b = np.searchsorted(active, [low*100, high*100])
        if b <= a:
            return low + (high-low)*(k-left)/(right-left), low, 'estimated'
        if not k:
            return int(active[a])/100, low, 'estimated'
        target = int(a + round((b-a-1)*(k-left)/(right-left)))
        # Snap near a real breath. Proximity dominates except for long pauses.
        radius = min(36, int(.18*(b-a)))
        candidates = [int(p) for p in gaps if a <= p < b and abs(p-target) <= radius
                      and min(abs(active[p]-active[target]), abs(active[p-1]-active[target])) <= 125]
        best = min(candidates, key=lambda p: abs(p-target)-min(50, active[p]-active[p-1])*.12,
                   default=target)
        if best in candidates:
            low = max(low, (int(active[best-1])+1)/100)
        return int(active[best])/100, low, 'estimated'
    return locate


def _check_clock(tokens, level):
    """Do not trust a complete but grossly displaced or compressed clock."""
    active = np.flatnonzero(level['env'] > 2 * level['quiet'])
    # A word placed entirely in a long silence is not an anchor. Leave room
    # for consonants, encoder delay and the service's coarse timestamp grid.
    result = []
    for word in tokens:
        if word is not None:
            i = int(np.searchsorted(active, word.start*100-25))
            if i == len(active) or active[i] > word.end*100+25:
                word = None
        result.append(word)
    if all(result):
        outside = (active < result[0].start*100 - 25) | (active > result[-1].end*100 + 25)
        if np.count_nonzero(outside) > max(65, .22*len(active)):
            return [None]*len(tokens)
    return result


def _picture(anchor, lower, fps, level):
    """Prefer a frame in the last quiet part of the gap preceding this word."""
    env = level['env']
    lo = math.ceil(max(lower, anchor-.16)*fps - 1e-7)
    hi = math.floor(anchor*fps + 1e-7)
    if lo > hi:
        # Continuous speech can leave no free frame between two phonemes.
        return round(anchor*fps), False
    quiet = []
    for frame in range(lo, hi+1):
        mid = round(100*frame/fps)
        if 1 <= mid < len(env)-1 and max(env[mid-1:mid+2]) < level['quiet']:
            quiet.append(frame)
    target = (anchor-.05)*fps
    if quiet:
        return min(quiet, key=lambda f: abs(f-target)), True
    return max(lo, min(hi, round(target))), False


def _relative_words(tokens, start, end):
    """For ear.inspect only. Never present a fractional word as a true word."""
    words = []
    for i, word in enumerate(tokens):
        if not word:
            return None
        if not i or word is not tokens[i-1]:
            a, b = max(start, word.start), min(end, word.end)
            if a >= b:
                return None
            words.append((word.text, round(a-start, 7), round(b-start, 7)))
    return words


def map_story(pcm, events, items, fps):
    """Map a whole take to contiguous [first,last) frame windows and local cues.

    A shot's anchor and cue_anchors are seconds in the *full* take. Marks
    are seconds relative to its first frame. Last may include a fraction
    of a frame of padding at the end of the entire take, never between shots.
    """
    if type(fps) is not int or fps not in (24, 25, 30):
        raise ValueError('整篇旁白只支持 24、25 或 30 帧')
    if not isinstance(pcm, np.ndarray) or pcm.dtype != np.dtype('<i2') or pcm.ndim != 1:
        raise ValueError('整篇旁白需要 24 kHz 单声道 PCM16')
    script, cuts = _script(items)
    level = _levels(pcm, RATE)
    if not level or level['active'] < 3:
        raise ValueError('整篇录音未检出有效人声')
    duration = len(pcm)/RATE
    total = math.ceil(len(pcm)/(RATE//fps))
    count = sum(map(len, cuts))
    if total < 2*count:
        raise ValueError('配音过短，无法为每条字幕保留至少两帧')
    tokens = _check_clock(_tokens(events, script, duration), level)
    locate = _anchors(tokens, level, duration)
    frames, anchors, methods = [], [], []
    for offsets in cuts:
        for k in offsets:
            anchor, lower, status = locate(k)
            frame, quiet = _picture(anchor, lower, fps, level)
            if not frames:
                frame, method = 0, '全篇开头'
            else:
                frame = max(frames[-1]+2, min(total-2*(count-len(frames)), frame))
                method = {'word': '字时与气口' if quiet else '字词时间',
                          'interpolated': '词内插值', 'estimated': '发声与停顿估算'}[status]
            frames.append(frame)
            anchors.append(round(anchor, 6))
            methods.append(method)
    frames.append(total)
    rows, j = [], 0
    for i, offsets in enumerate(cuts):
        k = j + len(offsets)
        first, last = frames[j], frames[k]
        a, b = offsets[0], cuts[i+1][0] if i+1 < len(cuts) else len(tokens)
        portion = tokens[a:b]
        start, end = first/fps, min(last/fps, duration)
        warnings = list(items[i].get('warnings', []))
        partial = ((portion[0] and portion[0].offset < a) or
                   (b < len(tokens) and tokens[b] and tokens[b].offset < b))
        words = None if partial else _relative_words(portion, start, end)
        if None in portion or (not words and not partial):
            status = 'estimated'
            warnings.append('部分整篇字时缺失或不可信，已按相邻字时、发声和停顿估算，请复听。')
        elif partial or any(tokens[pos].offset < pos for pos in offsets):
            status = 'interpolated'
            warnings.append('字幕或镜头位于同一个词内，已在词内等分估算，请复听。')
        else:
            status = 'word'
        # plan.captions rounds to milliseconds, mix.sync cuts at ceil(t*fps).
        # Round down to the millisecond so both switch on the intended frame.
        marks = [0.] + [round((frame*1000//fps)/1000-start, 6) for frame in frames[j+1:k]]
        if marks[-1] >= end-start or any(x >= y for x, y in zip(marks, marks[1:])):
            raise ValueError('整篇字幕时间重叠，请合并相邻短句')
        rows.append(dict(first=first, last=last, marks=marks, words=words, alignment=status,
                         warnings=warnings, anchor=anchors[j], cue_anchors=anchors[j:k],
                         lead_ms=round((anchors[j]-start)*1000), method=methods[j]))
        j = k
    return rows
