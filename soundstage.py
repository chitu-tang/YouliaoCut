"""Sparse, offline Foley for directed cuts. The dry narration remains authoritative."""
from __future__ import annotations

import math
from pathlib import Path
import wave

import numpy as np

import foley
import motion
import rhythm

RATE = foley.RATE
DURATION = dict(drop=.265, tap=.135, snap=.105, sweep=.255, air=.34, paper=.265)
_NAMES = dict(drop='水滴', tap='轻叩', snap='轻扣', sweep='掠过', air='气流', paper='翻纸')
_PRIORITY = dict(answer=5, turn=4, hook=3, show=2)
_AUTO = dict(keys='sweep', orbit='air', slide='sweep', trace='air', pop='snap', pulse='tap')


def _texture(name, n, seed):
    """Short contacts, paper fibres and filtered moving air. No sampled material."""
    t = np.arange(n) / RATE
    u = np.arange(n) / (n-1)
    rng = np.random.default_rng(seed)
    noise = rng.normal(size=n)
    def smooth(width):
        k = np.hanning(width)
        return np.convolve(noise, k / k.sum(), mode='same')
    soft = smooth(29)
    grain = smooth(7) - soft
    if name == 'tap':
        body = np.sin(2*math.pi*(321*t + 1.65*(1-np.exp(-84*t))))
        x = body*np.exp(-34*t) + (grain*1.17 + .17*noise)*np.exp(-155*t)
    elif name == 'drop':
        # A short rising bubble resonance after the initial water contact.
        phase = 2*math.pi*(1020*t + 21*(np.exp(-37*t)-1))
        x = .46*grain*np.exp(-140*t) + np.sin(phase)*np.exp(-23*t)*(1-np.exp(-410*t))
        bounce = np.maximum(0, t-.064)
        x += .36*np.sin(2*math.pi*(1340*bounce + 13*(np.exp(-45*bounce)-1)))*np.exp(-32*bounce)
        x += .34*soft*np.exp(-14*t)
    elif name == 'snap':
        t2 = np.maximum(t-.023, 0)
        x = (.6*grain + .22*noise)*np.exp(-185*t)
        x += (t2>0)*np.exp(-126*t2)*(grain+.51*np.sin(2*math.pi*713*t2))
    elif name == 'paper':
        x = np.zeros_like(t)
        for pos in [.13,.28,.355,.52,.66,.76,.85]:
            x += np.exp(-((u-pos)/rng.uniform(.014,.078))**2)
        x = (x+.18)*(grain+.27*noise+soft)*np.sin(math.pi*u)
    elif name == 'sweep':
        x = (soft*(1-u)*3 + .65*grain*u)*np.sin(math.pi*u)**2
    else:
        x = (smooth(53) + .13*grain)*np.sin(math.pi*u)**3
    fade = 14 if name in ('tap','snap','drop') else 140
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x / np.max(np.abs(x))


def _skip(beat, why):
    beat['sound_actual'] = dict(name='off', at=None, duration=0, source='off',
                                cue=beat.get('cue'), anchor_frame=None, reason=why)


def _event(s, tm, lines, fps):
    beat = s['beat']
    name = beat.get('sound', 'auto')
    if not isinstance(name, str) or name not in (*DURATION, 'auto', 'off'):
        raise ValueError('导演拟音可选 auto、off、tap、snap、sweep、air、drop 或 paper')
    if name == 'off' or beat.get('lock'):
        return _skip(beat, '本镜指定不加拟音')
    if s.get('effects'):
        return _skip(beat, '已有手工音效，不叠加')
    if tm['mode'] not in ('local','say') or s.get('audio'):
        return _skip(beat, '保留原声或静音')
    manual = name != 'auto'
    kind = beat.get('kind')
    if not manual and kind not in _PRIORITY:
        return _skip(beat, '留给旁白和停顿')
    cue = beat.get('cue', 1)
    if type(cue) is not int or not 1 <= cue <= len(lines):
        raise ValueError('拟音所指字幕在本镜不存在')
    row = lines[cue-1]
    first = tm['start_frame']
    last = motion.span(tm)
    lo = max(first + s.get('transition_frames', 0), math.ceil(row['start']*fps - .0001))
    end = min(tm['speech_end'], (first+last+1)/fps,
              tm['end_frame']/fps - s.get('fade_out',0), row['end'])
    # Prefer a visibly moving object to its label. Use bound frames, even on
    # re-render: review can move subtitles and the associated scene actions.
    candidates = []
    sync=beat.get('sync','auto')
    for act in rhythm.actions(s.get('draw', ()), first, last):
        if not act['usable'] or act['cue'] and not act['cue'][0] <= cue <= act['cue'][1]:
            continue
        a, b = max(lo, act['start_frame']), min(math.floor(end*fps), act['end_frame'])
        if b-a < 2:
            continue
        if sync!='auto':
            point=act['start_frame'] if sync=='start' else act['end_frame']
            if not lo<=point<end*fps:continue
            if name in ('tap','snap','drop') and end-point/fps<.075:continue
        exact = act['cue']==[cue,cue]
        landing = name=='drop' and act['type'] in ('keys','slide','orbit')
        score = (bool(act['cue']), act['op'] != 'text', landing,
                 exact if sync!='auto' else False, act['type'] != 'slide', b-a)
        candidates.append((score,a,b,act))
    # Separate light beams, shadows etc. can switch on together without an
    # interpolated motion. Anchor to the first visible frame, not the cut.
    arrivals = [first + math.ceil(last*obj['at']) for obj in s.get('draw', ())
                if obj.get('at') and 'motion' not in obj and obj.get('op') != 'text']
    onset = min((f for f in arrivals if lo <= f < end*fps), default=None)
    if candidates:
        _,a,b,act = max(candidates, key=lambda v:v[0])
        typ = act['type']
        if not manual:
            name = _AUTO[typ]
            if any(word in row['text'] for word in ('翻开','折纸','拆开信','翻页')):
                name = 'paper'
        if name in ('tap','snap','drop'):
            part = dict(pop=.61, pulse=.5, slide=.82, trace=.92).get(typ, .74)
        else:
            part = .22
        if name=='drop':
            part = 1 if typ in ('keys','orbit','slide') else 0
        # Use the actual landing frame for sync=end, even if the visual
        # itself starts in another cue. Never guess a cut-off landing.
        if sync!='auto':
            anchor=act['start_frame'] if sync=='start' else act['end_frame']
        else:
            anchor = a+round(part*(b-a))
        source = 'motion'
        cause = '跟随第 %d 条字幕的%s动作' % (cue,rhythm.LABELS[typ])
    elif beat.get('sync','auto')!='auto':
        return _skip(beat,'未找到对应字幕里的动作，不强加声音')
    elif onset is not None:
        name = name if manual else 'snap'
        anchor = onset
        source = 'motion'
        cause = '跟随第 %d 条字幕内的物件出现' % cue
    elif manual or kind in ('answer','turn'):
        name = name if manual else 'tap'
        anchor = lo
        source = 'caption'
        cause = '跟随第 %d 条字幕入场' % cue
    else:
        return _skip(beat, '没有合适的动作落点')
    # Place the body of a long sound at the anchor. Keep both edges within
    # this caption, away from the outgoing fade and the quiet hold.
    at = max(lo/fps, anchor/fps - (0 if name in ('tap','snap','drop') else DURATION[name]*.44))
    duration = min(DURATION[name], end-at)
    if duration < .075:
        return _skip(beat, '可用时间过短，保留停顿')
    return dict(name=name, at=round(at,6), duration=round(duration,6), anchor_frame=anchor,
                source=source, cue=cue, reason=cause+'，加入'+_NAMES[name])


def _overlay(pcm, event, seed):
    """Duck only the effect. Suppress it if it would clip or overwhelm quiet speech."""
    level = np.sqrt(np.mean(pcm.astype(float)**2))
    n = len(pcm)
    x = _texture(event['name'], n, seed)
    # 20 ms sidechain windows, interpolated to prevent gain steps.
    win = RATE//50
    y = np.pad(pcm.astype(float), (0, -n % win)).reshape(-1,win)
    envelope = np.sqrt(np.mean(y*y, axis=1))
    env = np.interp(np.arange(n), win*(np.arange(len(y))+.5), envelope)
    gain = 1/(1 + np.minimum(env/6000, 1.0))
    # Keep short impacts clear in a gap, 4–6 dB softer underneath dialogue.
    x *= min(32768*.34, 32768*.055/np.sqrt(np.mean(x*x))) * gain
    ceiling = np.maximum(0, 31000 - np.abs(pcm.astype(float)))
    change = np.rint(np.clip(x, -ceiling, ceiling))
    rms = np.sqrt(np.mean(change*change))
    if rms < 40:
        return False
    db = lambda a: round(20*math.log10(max(1,float(a))/32768),2)
    event.update(peak_dbfs=db(np.max(np.abs(change))), rms_dbfs=db(rms),
                 voice_dbfs=db(level), duck_db=db(np.sqrt(np.mean(gain*gain))*32768))
    pcm[:] = pcm + change
    return True


def mix(wav, scenes, timeline, cues, fps):
    """Rebuild per-shot cues after motion binding, then mix once on top of manual Foley."""
    if len(scenes) != len(timeline) or len(scenes) != len(cues):
        raise ValueError('拟音的分镜与时间线不匹配')
    wav = Path(wav)
    plans = []
    reserved = []
    for i, (scene, tm, cc) in enumerate(zip(scenes, timeline, cues)):
        if tm['mode'] != 'silent':
            reserved.extend(tm['start_frame']/fps + e.get('at',0) for e in scene.get('effects',()))
        if not scene.get('beat'):
            continue
        event = _event(scene, tm, cc, fps)
        if event:
            beat = scene['beat']
            priority = 10 if beat.get('sound','auto')!='auto' else _PRIORITY[beat['kind']]
            plans.append((priority, i, event))
    base = foley.mix(wav, [s if tm['mode']!='silent' else {} for s,tm in zip(scenes,timeline)],
                     timeline, fps)
    if not plans:
        return base
    with wave.open(str(base), 'rb') as src:
        if (src.getframerate(),src.getnchannels(),src.getsampwidth()) != (RATE,1,2):
            raise ValueError('导演拟音需要本机 24 kHz 单声道 PCM16 旁白')
        pcm = np.frombuffer(src.readframes(src.getnframes()), dtype='<i2').copy()
    budget = max(1, math.ceil(len(pcm)/RATE/9))
    used = 0
    for priority, i, event in sorted(plans, key=lambda p:-p[0]):
        beat = scenes[i]['beat']
        at = event['at']
        if (priority < 10 and used >= budget or
                any(abs(at-t) < (2.0 if priority==10 else 4.5) for t in reserved)):
            _skip(beat, '附近已有声音或点缀已足够，留白')
            continue
        start = round(RATE*at)
        n = round(RATE*event['duration'])
        if start < 0 or start+n > len(pcm):
            raise ValueError('拟音位置超出旁白文件')
        if not _overlay(pcm[start:start+n], event, i*131 + event['cue']):
            _skip(beat, '低峰值余量，不叠加拟音')
            continue
        beat['sound_actual'] = event
        reserved.append(at)
        used += 1
    if not used:
        return base
    dest = wav.with_name('mix.wav')
    with wave.open(str(dest),'wb') as dst:
        dst.setparams((1,2,RATE,0,'NONE','NONE'))
        dst.writeframes(pcm.tobytes())
    return dest
