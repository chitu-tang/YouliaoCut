"""Local listening cues measured from the final mono dry track.

This is an acoustic inspection, not ASR, an emotion classifier or a MOS model.
It reads only the finished project and never requests or modifies a take.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import wave

import numpy as np

from review_sound import _levels


def _pitch(pcm, rate, threshold):
    """Estimate periodicity on 40 ms windows, skipping weak or unvoiced frames."""
    # Average before decimation to restrict the cost on longer recordings.
    step = max(1, rate // 8000)
    x = pcm[:len(pcm)//step*step].reshape(-1,step).mean(axis=1)
    hz = rate / step
    n, hop = round(.04*hz), round(.02*hz)
    low, high = round(hz/460), round(hz/75)
    if len(x)<n or low<2:
        return {}
    frames = np.lib.stride_tricks.sliding_window_view(x,n)[::hop]
    pitch = []
    for frame in frames:
        s = frame - frame.mean()
        if np.mean(s*s) < threshold**2:
            continue
        # Normalize each lag by both overlapping parts of the signal. Prefer
        # the first strong local peak to avoid obvious octave-down errors.
        corr = np.correlate(s,s,mode='full')[n-1:n+high+1]
        energy = np.r_[0.,np.cumsum(s*s)]
        lags = np.arange(len(corr))
        corr /= np.sqrt(np.maximum(1.,energy[n-lags]*(energy[n]-energy[lags])))
        peaks = np.flatnonzero((corr[1:-1]>corr[:-2]) & (corr[1:-1]>=corr[2:]))+1
        peaks = peaks[(peaks>=low) & (peaks<=high)]
        if not len(peaks):
            continue
        good = peaks[corr[peaks]>=max(.58,.9*float(max(corr[peaks])))]
        if len(good):
            pitch.append(hz/good[0])
    if len(pitch)<12:
        return {}
    a,b,c = np.percentile(pitch,[10,50,90])
    return dict(median_hz=round(float(b),1), span_st=round(12*math.log2(c/a),2),
                tail_hz=round(float(np.median(pitch[-6:])),1), voiced_windows=len(pitch))


def _flag(row, code, message):
    row['flags'].append(dict(code=code,message=message))


def _measure(row, pcm, rate):
    level = _levels(pcm,rate)
    active = np.flatnonzero(level['env'] > level['quiet']*2) if level else []
    if len(active)<3:
        _flag(row,'quiet','干声中有效信号不足，请先检查这一镜的音频。')
        return
    a,b = int(active[0]),int(active[-1])+1
    duration = (b-a)/100
    # Interior pauses don't include the director's shot holds. Milliseconds
    # are approximate because measurement is done in 10 ms RMS windows.
    quiet = level['env'][a:b] < level['quiet']
    edges = np.flatnonzero(np.diff(np.r_[False,quiet,False])).reshape(-1,2)
    pauses = [dict(at=round(row['start']+(a+int(i))/100,3),ms=int(j-i)*10)
              for i,j in edges if j-i>=14]
    units = len(re.findall(r'[A-Za-z0-9]+|[^\W_a-zA-Z0-9]',row['text']))
    row.update(onset=round(row['start']+a/100,3), offset=round(row['start']+b/100,3),
               lead_ms=a*10, tail_ms=round((row['end']-row['start']-b/100)*1000),
               pauses=pauses, rms_dbfs=level['db'], peak_dbfs=level['peak'],
               units=units, units_per_second=round(units/duration,2),
               pitch=_pitch(pcm[a*rate//100:b*rate//100],rate,max(180,level['quiet']*3)))
    if row['lead_ms']>550:
        _flag(row,'late','开头留白超过 550 毫秒。听听画面是否在等旁白。')
    if units>=7 and units/duration>6.7:
        _flag(row,'rush','每秒超过 6.7 个字词。试着删减说明或放慢节奏。')
    if units>=8 and units/duration<2.2:
        _flag(row,'slow','平均每秒少于 2.2 个字词。核对拖长音或有意的留白。')
    if pauses and max(p['ms'] for p in pauses)>=800:
        _flag(row,'pause','镜内静音达到 800 毫秒。核对是否特意在等画面。')
    if duration>=5 and units>=20 and not pauses:
        _flag(row,'nonstop','连续五秒以上没有明显停顿。听听是否需要在转折处换气。')
    if duration>=1.5 and row['pitch'].get('span_st',99)<2:
        _flag(row,'narrow','可测音高变化不足两个半音。对照重点词听听语气。')
    if level['peak']>=-.1 and np.sum(np.abs(pcm.astype(np.int32))>=32760)>=3:
        _flag(row,'peak','多个采样点接近满幅，请听有无削波失真。')
    # Ignore intentionally soft trailing samples. A hard stop near a cut
    # matters most when the signal is still strong at the very last sample.
    if row['tail_ms']<20 and abs(int(pcm[-1]))>1500:
        _flag(row,'edge','切点仍有较强信号，请听尾字有没有被截断。')


def _word_gaps(folder, info, rows):
    """Use only adjacent word times on this polished timeline, never the raw take."""
    if not rows or not all(s['timing'].get('continuous') is True and
                           s['timing'].get('polished') is True for s in info['scenes']):
        return None
    path = folder/'停连记录.json'
    if path.is_symlink() or not path.is_file():
        return None
    try:
        report = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(report, dict) or not isinstance(report.get('pauses'), list):
        return None
    gaps = {}
    frame = 1/info['fps']
    for p in report['pauses']:
        if not isinstance(p, dict):
            continue
        i, j = p.get('shot'), p.get('next_shot')
        if type(i) is not int or type(j) is not int or j!=i+1 or not 1<=i<len(rows):
            continue
        a,b,ms = p.get('edited_start'),p.get('edited_end'),p.get('after_ms')
        if (type(ms) is not int or ms<0 or type(a) not in (float,int) or type(b) not in (float,int)
                or not rows[i-1]['start']<=a<=b<=rows[i]['end']
                or abs((b-a)*1000-ms)>2):
            continue
        # The cut can be rounded to an adjacent frame in closely joined speech.
        if a-frame<=rows[i-1]['end']<=b+frame:
            gaps[i] = (a,b,ms) if i not in gaps else None
    return gaps


def _compare(rows, word_gaps=None):
    voiced = [r['rms_dbfs'] for r in rows if 'rms_dbfs' in r]
    baseline = float(np.median(voiced)) if len(voiced)>=3 else None
    for i,r in enumerate(rows):
        if 'offset' not in r:
            continue
        if baseline is not None and abs(r['rms_dbfs']-baseline)>=5:
            _flag(r,'level','有效电平与全片中位数相差至少 5 dB。检查轻声或强调是否合意。')
        if i+1<len(rows) and 'onset' in rows[i+1]:
            gap = round(1000*(rows[i+1]['onset']-r['offset']))
            if word_gaps is not None:
                r.update(level_gap_ms=gap, gap_source='level')
                words = word_gaps.get(r['shot'])
                if words:
                    r['gap_start'],r['gap_end'],gap = words
                    r['gap_source'] = 'word'
            r['gap_ms']=gap
            if gap<80:
                _flag(r,'tight','到下一镜留白不足 80 毫秒。连听两句，检查换气。')
            elif gap>=1100:
                _flag(r,'gap','到下一镜留白达到 1.1 秒。检查是否需要这么久的停留。')
        trio = rows[i-2:i+1] if i>=2 else []
        if trio and all('tail_hz' in t.get('pitch',{}) and t['units']>=6 for t in trio):
            tails = [t['pitch']['tail_hz'] for t in trio]
            speed = [t['units_per_second'] for t in trio]
            if 12*math.log2(max(tails)/min(tails))<1 and max(speed)-min(speed)<.45:
                _flag(r,'similar','连续三镜尾部音高和语速都接近。回听前两镜，检查是否每句都用同一节奏收尾。')
    if rows and rows[-1].get('tail_ms',500)<180:
        _flag(rows[-1],'ending','结尾留白不足 180 毫秒。听听最后一个字能否自然收住。')


def write(folder, info, preview):
    """Inspect the final narration using the same frame clock as the export."""
    folder = Path(folder)
    build = folder/'build'
    voice = json.loads((folder/'voice.json').read_text(encoding='utf-8'))
    rows = []
    with wave.open(str(build/'narration.wav'),'rb') as src:
        rate = src.getframerate()
        if src.getnchannels()!=1 or src.getsampwidth()!=2 or rate<8000 or rate%100:
            raise ValueError('复听需要本包生成的单声道 16 位旁白')
        if len(voice['shots'])!=len(info['scenes']):
            raise ValueError('复听镜头数量与时间线不一致')
        for shot,scene in zip(voice['shots'],info['scenes']):
            tm = scene['timing']
            start,end = tm['start_frame']/info['fps'],tm['end_frame']/info['fps']
            a,b = round(start*rate),round(end*rate)
            if not 0<=a<b<=src.getnframes():
                raise ValueError('复听时间与干声长度不一致')
            src.setpos(a)
            pcm = np.frombuffer(src.readframes(b-a),dtype='<i2')
            if len(pcm)!=b-a:
                raise ValueError('干声音频未完整写入')
            take = shot.get('take') or {}
            direction = shot.get('direction') or {}
            row = dict(shot=shot['shot'], start=round(start,6), end=round(end,6),
                       text=shot['text'], delivery=shot['delivery'], source=take.get('source',tm.get('mode','')),
                       emotion=direction.get('emotion',''),instruction=direction.get('instruction',''),
                       planned_speed=direction.get('speed'),
                       alignment=shot.get('alignment'), flags=[], pauses=[], pitch={})
            _measure(row,pcm,rate)
            rows.append(row)
    word_gaps = _word_gaps(folder,info,rows)
    _compare(rows,word_gaps)
    summary = dict(shots=len(rows), flagged_shots=sum(bool(r['flags']) for r in rows),
                   findings=sum(len(r['flags']) for r in rows), pauses=sum(len(r['pauses']) for r in rows))
    report = dict(title=voice['title'],engine=voice['engine'],speaker=voice['speaker'],
                  preview=bool(preview), summary=summary, shots=rows, resolution_ms=10,
                  media=dict(film=not preview and (build/'film.mp4').is_file(),
                             mix=(build/'mix.wav').is_file(), receipt=(folder/'配音凭证.json').is_file()))
    raw = json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)
    (folder/'voice-review.json').write_text(raw+'\n',encoding='utf-8')
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    nav = '<a href="停连台.html">停连台</a>' if word_gaps is not None else ''
    page = template.replace('__POLISH__',nav).replace('__DATA__',raw.replace('<',r'\u003c'))
    (folder/'复听台.html').write_text(page,encoding='utf-8')
    print(f"复听台    实测镜内停顿 {summary['pauses']} 处    建议复听 {summary['flagged_shots']} 镜")
    return summary
