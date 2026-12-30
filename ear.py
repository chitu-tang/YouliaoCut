"""Conservative take-level prosody checks on 24 kHz dry speech.

Times in reports are relative to the original take, in seconds. A finding is
evidence for a listening decision, never an authenticity or emotion label.
Only a quiet interval supported by both the waveform and complete word
alignment can be removed. No punctuation, pitch or voiced sample is edited.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata

import numpy as np

from review_sound import _levels, _weight
from voice_review import _pitch


RATE = 24000
BLOCK = RATE // 100
HAN_PAIR = re.compile(r'[\u3400-\u9fff]{2}')


def _pcm(samples):
    x = np.asarray(samples)
    if x.ndim != 1 or x.dtype != np.dtype('<i2'):
        raise ValueError('审听需要 24 kHz 单声道 PCM16 干声')
    return x


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def _boundaries(text, words, seconds):
    """Map full transcript to true inter-word spaces, never interpolated ones."""
    letters = list(re.finditer(r'[^\W_]', text))
    script = ''.join(unicodedata.normalize('NFKC', m[0]) for m in letters)
    if len(script) != len(letters):
        return None
    cursor, last, edges = 0, 0., []
    for item in words or ():
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            return None
        word, start, end = item
        if not isinstance(word, str):
            return None
        part = ''.join(re.findall(r'[^\W_]', unicodedata.normalize('NFKC', word)))
        if not part:
            continue
        if (not script.startswith(part, cursor)
                or not all(type(t) in (int, float) and 0 <= t <= seconds + .08
                           for t in (start, end))
                or start < last - .001 or start >= end):
            return None
        if cursor:
            left, right = letters[cursor-1].end(), letters[cursor].start()
            edges.append((last, start, left, right))
        last = end
        cursor += len(part)
    return edges if cursor and cursor == len(script) else None


def _intentional(text, k, note, focus):
    # When the direction calls for an unpunctuated pause, prefer keeping it.
    note = re.sub(r'(?:(?:不要|不许|不用|别|不|勿)(?:在句中|额外)?|标点处才)(?:停顿?|换气|吸气|留白)', '', note)
    if not re.search('停|留白|换气|吸气|[等留空].{0,3}(?:拍|秒|气口)|等一等|留个空', note):
        return False
    anchors = re.findall('[「“《]([^」”》]+)[」”》]', note)
    if not anchors:
        return True
    return any(m.start() <= k <= m.end() for w in anchors + [focus] if w
               for m in re.finditer(re.escape(w), text))


def _cut(pcm, a, b, left, right, voice_db):
    """Intersect the measured pause and timestamp gap, with guard bands.

    Leave >= 170 ms in total. Require a continuous very quiet centre with
    no isolated burst. Snap both ends to near-zero samples to avoid clicks.
    """
    lo = max(a*BLOCK + 600, math.ceil(left*RATE) + 288)
    hi = min(b*BLOCK - 600, math.floor(right*RATE) - 288)
    step = RATE // 200
    count = (hi - lo) // step
    if count < 9:
        return None
    frames = pcm[lo:lo+count*step].reshape(count, step).astype(float)
    # At least 36 dB below this speaker, even in a very soft take.
    floor = min(32, 32768 * 10**((voice_db-36)/20))
    safe = ((np.max(np.abs(frames), axis=1) <= floor*2.5)
            & (np.mean(frames**2, axis=1) <= floor**2))
    start, end = max(_runs(safe), key=lambda t: t[1]-t[0], default=(0, 0))
    limit = min(140, 10*(b-a)-170) * (RATE//1000)
    width = min(limit, (end-start)*step)
    if width < 9*step:
        return None
    # Avoid changing energy at a join even inside the low-energy interval.
    i = lo + (start+end)*step//2 - width//2
    j = i + width
    i += int(np.argmin(np.abs(pcm[i-1:i-1+step].astype(int))))
    j -= int(np.argmin(np.abs(pcm[j-step+1:j+1].astype(int)[::-1])))
    if j-i < RATE*.04 or abs(int(pcm[i-1])) > 8 or abs(int(pcm[j])) > 8:
        return None
    return [i, j]


def _add(report, code, level, start, end, excerpt, reason, weight=0, **extra):
    report['findings'].append(dict(code=code, level=level, start=round(start, 4),
        end=round(end, 4), excerpt=excerpt, reason=reason, penalty=round(weight, 3), **extra))


def _gaps(report, pcm, level, text, edges, note, focus):
    env, gate = level['env'], level['quiet']
    for a, b in _runs(env < gate):
        if b-a < 14 or any(np.count_nonzero(side > gate*2) < 3 for side in
                           (env[max(0,a-15):a], env[b:b+15])):
            continue
        ms = (b-a)*10
        gap = dict(start=a/100, end=b/100, ms=ms, kind='uncertain')
        report['gaps'].append(gap)
        # The alignment clock may drift. Require substantial overlap and
        # reject competing boundaries, including punctuation near the pause.
        matches = [(l,r,i,j) for l,r,i,j in edges or ()
                   if min(r,b/100)-max(l,a/100) >= .075]
        label = ''
        if len(matches) == 1:
            l,r,i,j = matches[0]
            before = re.split(r'\W+', text[:i])[-1]
            after = re.split(r'\W+', text[j:])[0]
            label = before[-6:]+'｜'+after[:6]
            gap['excerpt'] = label
            if i != j:
                gap['kind'] = 'punctuation'
            elif not HAN_PAIR.fullmatch(text[i-1:i+1]):
                gap['kind'] = 'other'
            elif _intentional(text, i, note, focus):
                gap['kind'] = 'directed'
            elif ms >= 260 and r-l >= .16 and abs((l+r)/2-(a+b)/200) <= .19:
                gap['kind'] = 'split'
                cut = _cut(pcm, a, b, l, r, level['db'])
                reason = f'「{label}」之间没有标点，实测停了 {ms} 毫秒，可能打断了同一句话。'
                if not cut:
                    reason += '没有足够安静的区域可安全剪短。'
                _add(report, 'split', 'fix' if cut else 'retake', a/100, b/100,
                     label, reason, (ms-150)/100, cut=cut)
                continue
        if ms >= 800:
            _add(report, 'pause', 'review', a/100, b/100, label,
                 f'有 {ms} 毫秒低电平。可能是表演留白或换气，保留原声，请结合前后句复听。')


def _prosody(report, pcm, level, text, direction, first, last):
    metrics = report['metrics']
    note = direction.get('instruction', '')
    gates = max(180, level['quiet']*3)
    pitch = _pitch(pcm[first*BLOCK:last*BLOCK], RATE, gates)
    metrics['pitch'] = pitch
    span = (last-first)/100
    units = _weight(text)
    metrics['units_per_second'] = round(units/span, 2)
    if units >= 8 and units/span > 7:
        _add(report, 'rush', 'retake', first/100, last/100, text,
             f'每秒约 {units/span:.1f} 个字词，复听有没有挤字。', 1.5)
    if span >= 1.5 and units >= 6 and pitch.get('span_st', 99) < 1.8:
        _add(report, 'flat', 'retake', first/100, last/100, text,
             f'主要音高范围仅 {pitch["span_st"]:.1f} 个半音，复听是否过于平直。', 2)

    # Mandarin questions need not rise. Only test this when explicitly
    # directed, and compare the final voicing with its own local register.
    last_part = re.split('[。！!？?]', text.rstrip('。！？!? ”」'))[-1]
    gaps = report['gaps']
    if (text.rstrip(' ”」').endswith(('?', '？')) and re.search('上扬|扬起|往上抬|尾音.{0,3}提', note)
            and not re.search('[不别勿].{0,3}(扬|抬|提)', note)):
        a = max(first, last-80, round(gaps[-1]['end']*100) if gaps else 0)
        tail = _pitch(pcm[a*BLOCK:last*BLOCK], RATE, gates)
        near = _pitch(pcm[max(a,last-40)*BLOCK:last*BLOCK], RATE, gates)
        if tail and near and tail['voiced_windows'] >= 18:
            change = 12*math.log2(tail['tail_hz']/tail['median_hz'])
            short = 12*math.log2(near['tail_hz']/near['median_hz'])
            metrics['tail_vs_median_st'] = round(change, 2)
            if -9 <= change <= -3 and short < .5:
                _add(report, 'rise', 'retake', a/100, last/100, last_part,
                     f'指令希望问句上扬，末尾音高比近 {(last-a)*10} 毫秒中值低 {-change:.1f} 个半音。'
                     '普通话字调也会影响结果，请复听语气。', 1.5)
            elif abs(short) < .35 and abs(change) < 1:
                _add(report, 'rise', 'review', a/100, last/100, last_part,
                     f'指令希望问句上扬，尾音相对局部中值仅变化 {change:+.1f} 个半音。请复听。')

    if (re.search('渐弱|越来越轻|慢慢收住|慢慢放轻|最后.{0,6}轻声|结尾.{0,6}放轻', note)
            and not re.search('[不别勿].{0,4}(轻|弱|收住)', note)):
        if gaps:
            a, b = round(gaps[0]['start']*100), round(gaps[-1]['end']*100)
        else:
            width = min(55, (last-first)//3)
            a, b = first+width, last-width
        if min(a-first, last-b) >= 30:
            delta = (_levels(pcm[b*BLOCK:last*BLOCK], RATE)['db']
                     - _levels(pcm[first*BLOCK:a*BLOCK], RATE)['db'])
            metrics['closing_vs_opening_db'] = round(delta, 2)
            if delta > -1:
                clear = delta >= 2
                _add(report, 'soft', 'retake' if clear else 'review', b/100, last/100,
                     last_part, f'指令希望收轻，末段相对开头有效电平变化 {delta:+.1f} dB，请复听轻重。',
                     1.5 if clear else 0)

    if len(gaps) >= 3:
        pauses = [g['ms'] for g in gaps]
        if min(pauses) >= 200 and max(pauses)-min(pauses) <= 40:
            _add(report, 'meter', 'review', gaps[0]['start'], gaps[-1]['end'], text,
                 f'{len(gaps)} 次停顿都在 {min(pauses)} 至 {max(pauses)} 毫秒之间，复听是否像按节拍念稿。')


def inspect(pcm, text, direction, words=None):
    """Inspect one int16 take. words are (word, start_s, end_s), if available."""
    pcm = _pcm(pcm)
    duration = len(pcm)/RATE
    edges = _boundaries(text, words, duration)
    report = dict(findings=[], metrics={}, gaps=[], aligned=edges is not None,
                  pcm_sha256=hashlib.sha256(pcm.tobytes()).hexdigest())
    level = _levels(pcm, RATE)
    if np.sum(np.abs(pcm.astype(np.int32)) >= 32760) >= 3:
        _add(report, 'peak', 'retake', 0, duration, text, '多个采样点接近满幅，复听是否削波。', 20)
    # A near-constant DC offset or a few spikes must not count as speech.
    frames = pcm[:len(pcm)//BLOCK*BLOCK].reshape(-1, BLOCK)
    if (not level or level['active'] < 3
            or np.count_nonzero(np.std(frames, axis=1) > 32) < 3):
        _add(report, 'quiet', 'retake', 0, duration, text, '几乎没有有效人声，核实录音完整性。', 100)
        return report
    on = np.flatnonzero(level['env'] > 2*level['quiet'])
    first, last = int(on[0]), int(on[-1])+1
    report['metrics'].update(rms_dbfs=level['db'], peak_dbfs=level['peak'])
    _gaps(report, pcm, level, text, edges, direction.get('instruction',''), direction.get('focus',''))
    _prosody(report, pcm, level, text, direction, first, last)
    return report


def repair(pcm, report):
    """Return a new take and half-open sample ranges on the original clock."""
    pcm = _pcm(pcm)
    if report.get('pcm_sha256') != hashlib.sha256(pcm.tobytes()).hexdigest():
        raise ValueError('干声与审听记录不一致，未剪切')
    removed, chunks = [], []
    cursor = 0
    for f in report['findings']:
        if f['level'] != 'fix' or f['code'] != 'split':
            continue
        i, j = f['cut']
        if (not (cursor < i < j < len(pcm) and j-i <= .14*RATE)
                or np.max(np.abs(pcm[i:j].astype(np.int32))) > 80
                or abs(int(pcm[i-1])) > 8 or abs(int(pcm[j])) > 8):
            raise ValueError('静音剪点不安全，保留原始录音')
        chunks.append(pcm[cursor:i])
        removed.append((i, j))
        cursor = j
    if not removed:
        return pcm.copy(), []
    return np.concatenate(chunks+[pcm[cursor:]]), removed


def score(report):
    """Lower is better for this sentence only. Non-actionable cues cost zero."""
    return round(sum(f.get('penalty', 0) for f in report['findings']), 3)
