"""Review a real narration track and its encoded mix, without ASR or network calls.

The editor owns the media. This module only proposes bounded changes on the
rendered timeline. It never changes a source file or a caption's wording.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import subprocess
import wave

import numpy as np


def _db(amplitude):
    return round(20 * math.log10(max(float(amplitude), 1.0) / 32768), 2)


def _levels(samples, rate):
    """10 ms RMS blocks. Ignore low-level room noise and final padding in level comparisons."""
    block = rate // 100
    if len(samples) < block:
        return None
    values = samples.astype(np.float64)
    env = np.sqrt(np.mean(values[:len(values)//block*block].reshape(-1, block)**2, axis=1))
    quiet = max(34.0, min(210.0, float(np.percentile(env, 75)) * .035))
    active = env[env > quiet*2]
    return dict(env=env, quiet=quiet, active=len(active),
                db=_db(np.sqrt(np.mean(active**2)) if len(active) else 0),
                peak=_db(np.max(np.abs(values))))


def _tracks(info, media):
    """Measure the unmixed narration separately, so effects cannot drive gain adjustments."""
    film = media/'film.mp4'
    mix = None
    fps = info['fps']
    if film.is_file():
        raw = subprocess.check_output([
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'file',
            '-i', str(film), '-map', '0:a:0', '-ac', '1', '-ar', '8000', '-f', 's16le', 'pipe:1'])
        mix = np.frombuffer(raw, dtype='<i2')
    with wave.open(str(media/'narration.wav'), 'rb') as src:
        rate = src.getframerate()
        if src.getnchannels()!=1 or src.getsampwidth()!=2 or rate<100 or rate%100:
            raise ValueError('审片需要本包生成的单声道 16 位旁白')
        for scene in info['scenes']:
            tm = scene['timing']
            a, b = tm['start_frame']/fps, tm['speech_end']
            start, end = round(a*rate), round(b*rate)
            if not (0 <= start < end <= src.getnframes()):
                raise ValueError('旁白与镜头时间范围不符')
            src.setpos(start)
            dry = _levels(np.frombuffer(src.readframes(end-start), dtype='<i2'), rate)
            wet = _levels(mix[round(a*8000):round(b*8000)], 8000) if mix is not None else None
            yield scene, dry, wet


def _pauses(level):
    """Interior runs of low energy in centiseconds, supported by sound on both sides."""
    env, threshold = level['env'], level['quiet']
    mask = env < threshold
    # Join a single soft noisy block, never merge a real burst into a pause.
    mask[1:-1] |= mask[:-2] & mask[2:] & (env[1:-1] < threshold*3)
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    for a,b in edges.reshape(-1,2):
        if 11 <= b-a <= 75 and min(np.sum(env[max(0,a-10):a] > threshold*2),
                                    np.sum(env[b:b+10] > threshold*2)) >= 3:
            yield int(a), int(b)


def _weight(text):
    # Count runs of Latin characters as words instead of individual Chinese characters.
    return max(1, len(re.findall(r"[a-zA-Z0-9]+|[^\W_a-zA-Z0-9]", text)))


def _minimum(row):
    n = _weight(row['text'])
    return max(.55 if n<=2 else .75, n/7.5)


def _issue(scene, frame, code, message, *, cue=0, fix='', severity='warn', **details):
    shot = scene['number']
    return dict(shot=shot, frame=frame, key=f'{code}/{shot}/{cue}', code=code, severity=severity,
                message=message, fix=fix, cue=cue, **details)


def _caption_issues(scene, fps, level):
    tm = scene['timing']
    t0 = tm['start_frame']/fps
    locked = (tm['mode'] not in ('local','say','doubao') or
              any(k in scene for k in ('marks','caption_start','caption_end')))
    cues = [dict(r) for r in scene.get('cues',())]
    def frame(t):
        return max(tm['start_frame'], min(tm['end_frame']-1, math.ceil(t*fps-1e-6)))

    if not locked and len(cues)>1 and level:
        env, threshold = level['env'], level['quiet']
        gaps = list(_pauses(level))
        for k in range(1,len(cues)):
            left, right = cues[k-1], cues[k]
            cut = right['start']
            if abs(cut-left['end']) > .001:
                continue
            x = round((cut-t0)*100)
            # Prefer a pause already containing this cut. A nearby gap outside the
            # cut needs sustained signal at the old timing and a unique candidate.
            matches = [(a,b) for a,b in gaps if a <= x < b]
            if matches:
                a,b = matches[0]
                if b-x < 18:
                    continue
                reason = f'换字后仍有约 {(b-x)*10} 毫秒低电平'
            else:
                if x < 3 or x+3 > len(env) or min(env[x-3:x+3]) < threshold*3:
                    continue
                matches = [(a,b) for a,b in gaps if abs(b-6-x)<=34 and b-a>=13]
                if len(matches)!=1:
                    continue
                a,b = matches[0]
                reason = f'换字处有连续强音，附近有 {(b-a)*10} 毫秒停顿'
            # Hold the previous line until about 60 ms before the next onset.
            target = round(t0+(b-6)/100,3)
            if not (.08 <= abs(target-cut) <= .341):
                continue
            if (target-left['start'] < _minimum(left) or
                    right['end']-target < _minimum(right)):
                continue
            yield _issue(scene, frame(cut), 'cue_pause', f'第 {k+1} 条字幕{reason}。',
                         cue=k+1, fix=f'把换字点从 {cut:.3f} 秒移到 {target:.3f} 秒，留约 60 毫秒提前量。',
                         from_s=cut, to_s=target, text=right['text'],
                         evidence=dict(quiet_start=round(t0+a/100,3),quiet_end=round(t0+b/100,3),
                                       threshold_dbfs=_db(threshold)))
            left['end'] = right['start'] = target

    # No automatic stretching, deleting or rewording a line without sound evidence.
    for i, row in enumerate(scene.get('cues',()),1):
        span = row['end']-row['start']
        n = _weight(row['text'])
        if span < _minimum(row)-.001:
            rate = n/max(.001,span)
            yield _issue(scene, frame(row['start']), 'cue_rush',
                         f'第 {i} 条字幕共 {n} 个字词，显示 {span:.2f} 秒，约 {rate:.1f} 字词/秒。建议复听或精简。',
                         cue=i, text=row['text'], evidence=dict(seconds=round(span,3),units=n,
                                                               units_per_second=round(rate,2)))


def _volume(scene, dry, wet, peers):
    tm = scene['timing']
    first = tm['start_frame']
    if wet and (not wet['active'] or wet['db'] < -36):
        yield _issue(scene, first, 'mix_quiet', f"成片本镜有效电平约 {wet['db']:.1f} dBFS，请检查混音。",
                     evidence=dict(mix_dbfs=wet['db']))
    if not dry or dry['active']<35 or len(peers)<3:
        return
    baseline = round(float(np.median([r['db'] for r in peers])),2)
    difference = baseline-dry['db']
    if abs(difference)<=4.5:
        return
    evidence = dict(rms_dbfs=dry['db'], peak_dbfs=dry['peak'], median_dbfs=baseline,
                    mix_dbfs=wet['db'] if wet else None)
    old = scene.get('review_gain_db',0)
    # Keep a full dB of peak headroom and cap the total correction per shot.
    gain = max(-6.,min(6.,round(old+min(difference, -1.0-dry['peak']),2)))
    text = f"本镜有效旁白 {dry['db']:.1f} dBFS，同音色中位数 {baseline:.1f} dBFS。"
    # A mixed cohort with no consistent reference level may be intentional.
    if tm.get('continuous'):
        yield _issue(scene,first,'voice_balance',text+'整篇连读保留原始强弱，请结合前后句复听。',evidence=evidence)
    elif 2*sum(abs(r['db']-baseline)<=3 for r in peers)<=len(peers):
        yield _issue(scene, first, 'voice_balance',text+'各镜音量差异较大，缺少稳定参照，请复听。',evidence=evidence)
    elif (difference*(gain-old)<=0 or abs(gain-old)<2 or old
          or abs(difference-(gain-old))>4.4):
        yield _issue(scene, first, 'voice_balance',text+'增益余量有限或已调整，请复听。', evidence=evidence)
    else:
        yield _issue(scene, first, 'voice_balance', text, fix=f'本镜旁白增益调整 {gain:+.2f} dB。',
                     gain_db=gain, evidence=evidence)


def inspect(info, media):
    """Return reproducible observations; the energy envelope cannot verify pronunciation."""
    tracks = list(_tracks(info,Path(media)))
    cohorts = {}
    for scene,dry,wet in tracks:
        mode = scene['timing']['mode']
        if mode in ('local','say','doubao') and dry and dry['active']>=35:
            cohorts.setdefault(mode,[]).append(dry)
    issues = []
    for scene,dry,wet in tracks:
        issues.extend(_caption_issues(scene,info['fps'],dry))
        issues.extend(_volume(scene,dry,wet,cohorts.get(scene['timing']['mode'],[])))
    return issues


def repair(info, issues):
    """Apply only matching, bounded proposals to a copy of this exact timeline."""
    for issue in issues:
        if not issue.get('fix') or issue['code'] not in ('cue_pause','voice_balance'):
            continue
        scene = info['scenes'][issue['shot']-1]
        if scene['timing']['mode'] not in ('local','say','doubao'):
            continue
        if issue['code']=='voice_balance':
            if scene['timing'].get('continuous'):continue
            gain = issue['gain_db']
            if -6<=gain<=6 and not scene.get('review_gain_db'):
                scene['review_gain_db'] = gain
            continue
        if any(k in scene for k in ('marks','caption_start','caption_end')):
            continue
        k = issue['cue']-1
        if not 0<k<len(scene['cues']):
            continue
        left,right = scene['cues'][k-1:k+1]
        target = issue['to_s']
        if (left['end']==right['start']==issue['from_s'] and
                abs(right['start']-target)<=.341 and target-left['start']>=_minimum(left)
                and right['end']-target>=_minimum(right)):
            left['end'] = right['start'] = target
