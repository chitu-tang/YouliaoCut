"""Inspect real frames locally at 8 Hz, with a 60 s decode budget per call.

The focus estimate finds high-contrast image regions. It cannot identify a
person or prove an action. A boundary is a sampled visual discontinuity, so
the original frame cut can differ by roughly one sample interval.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

import media_render as media

RATE = 8
MAX_SECONDS = 60
MAX_SIDE = 256


def _unit(x):
    return round(max(0., min(1., float(x))), 5)


def _fit(w, h, sar=1.):
    # Decode with square pixels. Account for display rotation in media._probe.
    scale = MAX_SIDE / max(w*sar, h)
    return max(1, round(w*sar*scale)), max(1, round(h*scale))


def _focus(rgb):
    # A contrast map at two scales gives large subjects weight even if their
    # interior is nearly uniform. Soft border weights reduce subtitle bias.
    image = rgb.resize((96, 60), Image.Resampling.BILINEAR)
    pixels = np.asarray(image, dtype=np.float32)
    median = np.median(pixels.reshape(-1, 3), axis=0)
    local = np.asarray(image.filter(ImageFilter.BoxBlur(5)), dtype=np.float32)
    delta = pixels-median
    chroma = delta-delta.mean(axis=2, keepdims=True)
    mass = (delta**2 + 2*(pixels-local)**2 + 12*chroma**2).mean(axis=2)
    top = float(mass.max())
    if top < 64.:
        return [.5, .5]
    weight = Image.fromarray((mass*(255./top)).astype(np.uint8))
    score = np.asarray(weight.filter(ImageFilter.BoxBlur(2)), dtype=np.float32)
    x = (np.arange(96)+.5)/96
    y = (np.arange(60)+.5)[:, None]/60
    score = score * (1.-3.1*(x-.5)**2) * (1.-3.1*(y-.5)**2)
    keep = np.maximum(0., score-.35*score.max())
    total = keep.sum()
    if total < 1:
        return [.5, .5]
    return [_unit((keep*x).sum()/total), _unit((keep*y).sum()/total)]


def infer_focus(image):
    """Return normalized visual saliency centroid [x,y] in oriented coordinates."""
    return _focus(image.convert('RGB'))


def _measure(image, t):
    gray = np.asarray(image.convert('L'), dtype=np.float32)
    std = gray.std()
    extent = np.ptp(gray)
    # Contrast-normalized edge energy. Do not categorically reject night shots
    # with one small bright object, or a light slide with dark lettering.
    if min(gray.shape) > 2:
        lap = (4*gray[1:-1, 1:-1]-gray[1:-1, :-2]-gray[1:-1, 2:]
               -gray[:-2, 1:-1]-gray[2:, 1:-1])
        detail = float(lap.std())/(8+float(std))
    else:
        detail = 0.
    sharp = _unit(1-math.exp(-2.4*detail))
    contrast = _unit(std/42)
    quality = _unit(.45*sharp + .30*contrast + .25*_unit(extent/128))
    if std < 1.5 or extent < 10:
        quality = 0.
    return dict(time=t, image=image, sharpness=sharp, brightness=_unit(gray.mean()/255),
                contrast=contrast, quality=quality, focus=_focus(image),
                cut=False, flash=False, motion=0.)


def _signature(image):
    small = np.asarray(image.resize((64, 36), Image.Resampling.BILINEAR))
    # Keep chroma. Equal-luma scenes can look entirely different to a viewer.
    hist = np.concatenate([np.bincount((small[:, :, k] >> 4).ravel(), minlength=16)
                           for k in range(3)]).astype(np.float32)
    return small.astype(np.float32)/255, hist/small.size


def _delta(a, b):
    diff = np.abs(a[0]-b[0]).mean(axis=2)
    level = float(diff.mean())
    hist = float(np.abs(a[1]-b[1]).sum())/2
    # Small localized actions can matter more than a slow full-frame pan.
    blocks = diff.reshape(9, 4, 16, 4).mean(axis=(1, 3)).ravel()
    local = float(np.partition(blocks, -6)[-6:].mean())
    change = max(0., .45*level + .55*local - .004)
    motion = _unit(1-math.exp(-8*change))
    return level, hist, motion


def _segment(frames, end):
    signs = [_signature(f['image']) for f in frames]
    deltas = [(0., 0., 0.)] + [_delta(a,b) for a,b in zip(signs,signs[1:])]
    for i in range(1, len(frames)-1):
        if min(deltas[i][0], deltas[i+1][0])>.12:
            near = _delta(signs[i-1], signs[i+1])[0]
            if near < .025:
                frames[i].update(flash=True, quality=0.)
    boundaries = [0]
    for i in range(1, len(frames)):
        if frames[i]['flash'] or frames[i-1]['flash']:
            continue
        level, hist, motion = deltas[i]
        nearby = [deltas[j][0] for j in range(max(1,i-2), min(len(frames),i+3)) if j != i]
        jump = level > 2.8*max(.018, sum(nearby)/max(1,len(nearby)))
        if (level>.36 or (level>.08 and hist>.52) or
                (jump and (level>.17 or (hist>.25 and level>.075)))):
            frames[i]['cut'] = True
            boundaries.append(i)
        else:
            frames[i]['motion'] = motion
    segments = []
    for left,right in zip(boundaries, boundaries[1:]+[len(frames)]):
        # Locate a sustained movement, not a flash or the inter-shot jump.
        def activity(i):
            values = [frames[k]['motion'] for k in range(max(left,i-1),min(right,i+2))]
            return (.5*frames[i]['motion']+.5*sum(values)/len(values))*frames[i]['quality']
        peak = max(range(left,right), key=activity)
        segments.append(dict(start=frames[left]['time'],
                             end=frames[right]['time'] if right<len(frames) else end,
                             peak=frames[peak]['time'], moment=_unit(activity(peak))))
    return segments


def scan(path: Path, kind: str, *, duration=None, start=0., seconds=MAX_SECONDS):
    """Return RGB thumbnails and scores. All times are absolute source seconds.

    An optional known duration caps the scan, never extending beyond the probe.
    start and seconds can request a later window. Long videos are marked as
    truncated and never scored outside [start,end). FFmpeg runs with a 25 s
    timeout per probe/decode and can only read this one file via stdin.
    """
    p, still = media._file(path, kind, start)
    if not media._number(seconds, MAX_SECONDS) or seconds <= 0:
        raise ValueError(f'单次扫描时长需大于 0 且不超过 {MAX_SECONDS} 秒')
    if still:
        image = media._photo(p)
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        row = _measure(image, 0.)
        return dict(duration=None, start=0., end=0., rate=RATE, truncated=False,
                    frames=[row], segments=[dict(start=0., end=0., peak=0., moment=0.)])
    w, h, length, sar = media._probe(p, start)
    if duration is not None:
        if type(duration) not in (float, int) or not start < duration <= 1e9:
            raise ValueError('已知视频时长必须大于扫描起点')
    stop = min(length, duration if duration is not None else length, start+seconds)
    count = min(RATE*MAX_SECONDS, max(1,math.ceil((stop-start)*RATE-1e-8)))
    tw, th = _fit(w,h,sar)
    vf = f'fps={RATE}:start_time=0:eof_action=pass,scale={tw}:{th}:flags=area,setsar=1'
    raw = media._capture(p,media._cmd(start,vf,count))
    size = tw*th*3
    if not raw or len(raw)%size or len(raw)>count*size:
        raise ValueError(f'没有读到完整的素材抽帧 {p.name}')
    frames = []
    for i in range(len(raw)//size):
        image = Image.frombytes('RGB', (tw,th), raw[i*size:(i+1)*size])
        frames.append(_measure(image, start+i/RATE))
    del raw
    end = min(stop,start+len(frames)/RATE)
    return dict(duration=length, start=start, end=end, rate=RATE,
                truncated=(start > 0 or end < length-1e-8),
                frames=frames, segments=_segment(frames,end))
