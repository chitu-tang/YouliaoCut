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


def _event(s, tm, lines, fps, *, enhanced=False):
    beat = s['beat']
    name = beat.get('sound', 'auto')
    if not isinstance(name, str) or name not in (*DURATION, 'auto', 'off'):
        raise ValueError('导演拟音可选 auto、off、tap、snap、sweep、air、drop 或 paper')
    if name == 'off' or beat.get('lock'):
        return _skip(beat, '本镜指定不加拟音')
    if s.get('effects'):
        return _skip(beat, '已有手工音效，不叠加')
    if tm['mode'] not in ('local','say','doubao') or s.get('audio'):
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
        if enhanced and sync=='auto' and name in _SUSTAINED:
            score = (bool(act['cue']), act['op'] != 'text', exact, b-a)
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
    elif manual and s.get('kind')=='material' and sync in ('auto','start') and (clip:=next(
            (c for c in s['clips'] if c.get('cue',cue)==cue and
             ('peak_offset' in c or (sync=='start' and c['first']==lo))),None)):
        point=clip['first']+clip.get('peak_offset',0)
        at_peak='peak_offset' in clip and lo<=point<=(end-.075)*fps
        anchor=point if at_peak else lo
        source = 'motion' if at_peak else 'caption'
        cause = '跟随第 %d 条字幕的素材切入点' % cue
        if at_peak:cause='跟随第 %d 条字幕中画面运动的局部峰值' % cue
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
    if enhanced and sync=='start':
        at = anchor/fps
    duration = min(DURATION[name], end-at)
    if duration < .075:
        return _skip(beat, '可用时间过短，保留停顿')
    event = dict(name=name, at=round(at,6), duration=round(duration,6), anchor_frame=anchor,
                 source=source, cue=cue, reason=cause+'，加入'+_NAMES[name])
    if enhanced and candidates and name in _SUSTAINED and sync=='auto' and (b-a)/fps>=.075:
        event['_window'] = (a,b)
    return event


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


# Directed voice mode. Keep the old synthesis and mix for replaying previous films.
_SUSTAINED = ('air', 'paper', 'sweep')


def _layered(name, n, seed):
    """Short physical contacts and moving noise bands. No samples or external files."""
    rng = np.random.default_rng(seed)
    t = np.arange(n)/RATE
    u = np.arange(n)/(n-1)
    noise = rng.normal(size=n)

    colour = rng.uniform(.91, 1.08)

    def soft(width):
        k = np.hanning(width)
        return np.convolve(noise, k/k.sum(), mode='same')

    def ring(freq, decay, delay=0, rise=0):
        freq *= colour
        age = np.maximum(0., t-delay)
        phase = freq*age - rise*(1-np.exp(-40*age))/40
        return np.sin(math.tau*phase)*np.exp(-decay*age)

    low, mid, high = soft(61), soft(21), soft(7)
    grain = high-mid
    body = mid-low
    if name == 'drop':
        # Impact, expanding bubble, smaller return splash and lapping tail.
        x = .5*grain*np.exp(-96*t) + .24*body*np.exp(-14*t)
        x += ring(1180, 24, .002, 839) + .36*ring(1540, 37, .068, 591)
        x += .12*ring(1890, 38, .121, 590)
    elif name == 'tap':
        # A felted strike with short, unevenly spaced resonances.
        x = .95*grain*np.exp(-139*t) + .46*body*np.exp(-75*t)
        x += .54*ring(389, 37, rise=46) + .42*ring(905, 48) + .24*ring(1559, 79)
    elif name == 'snap':
        contact = np.exp(-151*t) + .5*np.exp(-189*np.abs(t-.026))
        x = (grain+noise*.18)*contact
        x += .37*ring(836, 89) + .25*ring(1710, 90, .019) + .17*ring(398, 73, .028)
    elif name == 'paper':
        # Crackle in several short clusters across the sweep of the page.
        edges = np.zeros_like(t)
        for pos in (.06, .19, .25, .47, .56, .69, .85):
            edges += np.exp(-((u-pos)/rng.uniform(.019, .075))**2)
        x = (grain*.8+body+.07*noise)*(.25+edges)*np.sin(math.pi*u)**.58
    else:
        # Sweep away from the listener by moving energy into darker bands.
        bright = body*.5 + grain*.38 if name == 'sweep' else body*.65 + grain*.085
        dark = low-soft(229)+body*.4
        x = ((1-u)*bright+u*dark)*np.sin(math.pi*u)**1.75

    # Short, diffuse early reflections sit behind the direct sound in mono.
    y = x.copy()
    for delay, strength in ((.009, .18), (.018, -.115), (.029, .073)):
        lag = round(RATE*delay)
        y[lag:] += x[:-lag]*strength
    edge = 15 if name not in _SUSTAINED else round(.006*RATE)
    y[:edge] *= np.linspace(0, 1, edge)
    y[-edge:] *= np.linspace(1, 0, edge)
    y /= np.max(np.abs(y))
    if name in ('tap', 'snap'):
        y = np.tanh(1.95*y)/np.tanh(1.95)
    return y


def _flow(event, bounds, tm, pcm, fps):
    """Fit the body of an unpinned whoosh within its actual visible action."""
    a, b = bounds
    span = (b-a)/fps
    length = min(DURATION[event['name']]*1.35, max(.12, .72*span), span)
    n = round(length*RATE)
    first, last = math.ceil(a+length*fps/2), math.floor(b-length*fps/2)
    if first>last:
        # A very short action may straddle a half-frame.
        first = last = (a+b)//2
    nominal = round(a+.44*(b-a))
    nominal = min(last, max(first, nominal))
    radius = round(.16*fps)
    # Timing hints are relative to the shot. A pause must be audible in the
    # waveform as well, so a stale or inaccurate hint cannot force a shift.
    pauses = [(phrase['end'], phrase['end']+phrase['pause_ms']/1000)
              for phrase in tm.get('delivery', {}).get('phrases', [])
              if phrase.get('pause_ms', 0)>0]
    frame_samples = RATE//fps
    if a<0 or b*frame_samples>len(pcm):
        raise ValueError('拟音动作超出旁白文件')
    half = min(n//4, round(.045*RATE))

    def evaluate(frame):
        start = max(a*frame_samples, min(b*frame_samples-n, frame*frame_samples-n//2))
        center = start+n//2
        region = pcm[center-half:center+half].astype(float)
        rms = math.sqrt(np.mean(region*region))
        local = center/RATE-tm['start_frame']/fps
        quiet = rms < 650
        pause = quiet and any(left<=local<=right for left,right in pauses)
        cost = 20*math.log10(max(180, rms))+1.25*abs(frame-nominal)-3*pause
        return cost, frame, start, pause, quiet

    _, frame, start, pause, quiet = min(evaluate(f) for f in range(
        max(first, nominal-radius), min(last, nominal+radius)+1))
    event.update(anchor_frame=frame, at=round(start/RATE, 6), duration=round(n/RATE, 6))
    if quiet:
        event['reason'] += '，重心放在句间停顿' if pause else '，重心放在人声较轻处'


def _blend(pcm, event, seed, reference):
    """Smooth dialogue ducking plus a look-ahead limiter on the effect only."""
    dry = pcm.astype(float)
    n = len(pcm)
    effect = _layered(event['name'], n, seed)
    def db(x):
        return round(20*math.log10(max(1., float(x))/32768), 2)

    def rms(x):
        return math.sqrt(np.mean(x*x))

    # Ten-millisecond RMS blocks with a little anticipation and a slower
    # release. Keep consonants clear without gating the tail on every syllable.
    block = RATE//100
    chunks = np.pad(dry, (0, -n % block)).reshape(-1,block)
    levels = np.sqrt(np.mean(chunks*chunks, axis=1))
    envelope = np.maximum(levels,np.r_[levels[1:],0]*.84)
    for i in range(1,len(envelope)):
        envelope[i] = max(envelope[i], envelope[i-1]*.8)
    env = np.interp(np.arange(n), block*(np.arange(len(levels))+.5), envelope)
    depth = 5.5 if event['name'] in ('snap','tap') else 6.8
    duck = 10**(-depth*np.clip((env-180)/max(1200,reference),0,1)/20)
    # Bring soft details forward only in pauses. Limit both mean and peak.
    nominal = min(.063*32768, max(700, .44*reference))
    if event['name'] in ('air','sweep'):
        nominal *= .78
    effect *= min(.34*32768, nominal/rms(effect))
    signal = effect*duck
    room = np.maximum(0, 31600-np.abs(dry))
    caps = np.minimum(1., room/np.maximum(np.abs(signal), 1.))
    # The gain at each edge protects both adjacent blocks. Interpolating then
    # cannot exceed the most restrictive sample in either block.
    block = RATE//250
    minima = np.pad(caps, (0, -n % block), constant_values=1).reshape(-1,block).min(axis=1)
    edges = np.minimum(np.r_[1,minima],np.r_[minima,1])
    limiter = np.interp(np.arange(n), np.arange(len(edges))*block, edges)
    change = np.rint(signal*limiter)
    if rms(change)<40:
        return False
    gain_db = db(32768*rms(signal)/rms(effect))
    event.update(peak_dbfs=db(np.max(np.abs(change))), rms_dbfs=db(rms(change)),
                 voice_dbfs=db(rms(dry)), duck_db=gain_db)
    if gain_db<=-1:
        event['reason'] += f'，随人声压低拟音 {-gain_db:g} dB'
    pcm[:] = dry + change
    return True


def _reference(pcm, tm, fps):
    """Use the upper quartile of the shot's 20 ms levels as a voice reference."""
    start = tm['start_frame']*(RATE//fps)
    end = round(tm['speech_end']*RATE)
    window = pcm[start:end].astype(float)
    block = RATE//50
    levels = np.pad(window, (0, -len(window) % block)).reshape(-1,block)
    rms = np.sqrt(np.mean(levels*levels, axis=1))
    active = rms[rms>200]
    return float(np.percentile(active, 75)) if len(active) else 3200.


def mix(wav, scenes, timeline, cues, fps, *, enhanced=False):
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
        event = _event(scene, tm, cc, fps, enhanced=enhanced)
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
        tm = timeline[i]
        bounds = event.pop('_window', None)
        if bounds:
            _flow(event, bounds, tm, pcm, fps)
        at = event['at']
        if (priority < 10 and used >= budget or
                any(abs(at-t) < (2.0 if priority==10 else 4.5) for t in reserved)):
            _skip(beat, '附近已有声音或点缀已足够，留白')
            continue
        start = round(RATE*at)
        n = round(RATE*event['duration'])
        if start < 0 or start+n > len(pcm):
            raise ValueError('拟音位置超出旁白文件')
        seed = i*131 + event['cue']
        if enhanced:
            ok = _blend(pcm[start:start+n], event, seed, _reference(pcm, tm, fps))
        else:
            ok = _overlay(pcm[start:start+n], event, seed)
        if not ok:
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
