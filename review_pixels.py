"""Conservative luma checks on the encoded film. No still-image inference or edits."""
from __future__ import annotations
import math
from pathlib import Path
import subprocess

import numpy as np
import motion
import rhythm


def _moving(scene, fps, lo, hi):
    """One long, explicit translation per shot. Ignore text, fine strokes and intentional holds."""
    start = scene['timing']['start_frame']
    length = motion.span(scene['timing'])
    windows = []
    for action in rhythm.actions(scene.get('draw', []), start, length):
        if (not action['usable'] or action['type'] not in ('orbit','slide','keys')
                or len(action['path']) != 1 or action['op'] not in ('group','circle','rect')):
            continue
        a,b = max(lo,action['start_frame']), min(hi-1,action['end_frame'])
        if b-a < fps*.8:
            continue
        node = scene['draw'][action['path'][0]]
        points = [motion.pose(node, (f-start)/length)[:2] for f in (a,(a+b)/2,b)]
        distance = sum(math.dist(x,y) for x,y in zip(points,points[1:]))
        if distance>=100 and all(60<x<1860 and 160<y<735 for x,y in points):
            windows.append((b-a,a,b,round(distance)))
    return max(windows, default=None)


def _measure(scene, fps, frames):
    tm = scene['timing']
    start,end = tm['start_frame'],tm['end_frame']
    lo = max(math.ceil(.22*fps),start+scene.get('transition_frames',0))
    hi = end - math.ceil(scene.get('fade_out',0)*fps)
    window = _moving(scene,fps,lo,hi)
    shot = scene['number']
    def issue(code,f,message,**measurements):
        return dict(key=f'{code}/{shot}',code=code,shot=shot,frame=f,severity='warn',
                    message=message,fix='',observed=measurements)

    two = prior = anchor = None
    blank = longest = changed = 0
    flash = None
    clips=scene.get('clips',[])
    skip = 14 if scene.get('channel') or any(c['kind'].startswith('ai_') for c in clips) else 0
    for j,c in enumerate(clips,1):
        if c['warnings']:
            label='素材 '+str(j)+'　'+'。'.join(c['warnings'])
            yield dict(issue('media_review',c['first'],label),key=f'media_review/{shot}/{j}')
    for f in range(start,end):
        pixels = next(frames)
        if f<lo or f>=hi:
            continue
        im = pixels[skip:].astype(np.int16)
        # Allow scattered dots / compression noise, but not a small connected subject.
        mode = int(np.bincount(im.ravel(),minlength=256).argmax())
        different = np.abs(im-mode)>5
        sparse = np.count_nonzero(different) <= im.size*.004
        if sparse and np.max(different.reshape(-1,2,24,8).sum(axis=(1,3)))<=10:
            blank+=1
            if blank>longest:
                longest, last = blank,f
        else:
            blank = 0

        if two is not None and flash is None:
            left = float(np.abs(im-prior).mean())
            if left>32:
                right = float(np.abs(two-prior).mean())
                outside = float(np.abs(two-im).mean())
                if right>32 and outside<2.5:
                    flash = issue('pixel_flash',f-1,
                                  f'检测到单帧突变。与前后帧平均亮度差均超过 32 级，两侧帧相差 {outside:.1f} 级。请确认是否有意闪白或闪黑。',
                                  neighbors_mae=round(outside,2),deltas=[round(right,2),round(left,2)])
        two,prior = prior,im
        if window and window[1]<=f<=window[2]:
            if anchor is None:
                anchor = im
            changed = max(changed,int(np.count_nonzero(np.abs(im-anchor)>10)))

    if longest >= math.ceil(.3*fps):
        first = last-longest+1
        yield issue('pixel_blank',(first+last)//2,
                    f'主要画面连续 {longest} 帧接近纯色，约 {longest/fps:.2f} 秒。请确认是否有意留白。',
                    first_frame=first,last_frame=last,frames=longest)
    elif window and anchor is not None and changed<=8:
        _,a,b,distance=window
        yield issue('pixel_still',(a+b)//2,
                    f'计划位移约 {distance} 像素，连续 {b-a+1} 帧的缩略画面却几乎不变。请检查动作是否可见。',
                    first_frame=a,last_frame=b,design_pixels=distance,max_changed_pixels=changed)
    if flash:
        yield flash


def inspect(info,media):
    """Decode every frame as 192 x 108, discarding everything below the caption boundary."""
    cmd=['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','file',
         '-threads','2','-filter_threads','1','-i',str(Path(media)/'film.mp4'),
         '-an','-map','0:v:0','-vf','scale=192:108:flags=area,format=gray,crop=192:78:0:0',
         '-fps_mode','passthrough','-f','rawvideo','pipe:1']
    issues=[]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
        def frames():
            while True:
                buf=proc.stdout.read(78*192)
                if len(buf)!=78*192:
                    raise ValueError('逐帧审片时成片比时间线短')
                yield np.frombuffer(buf,dtype=np.uint8).reshape(78,192)
        try:
            stream=frames()
            pos=0
            for scene in info['scenes']:
                if scene['timing']['start_frame']!=pos:
                    raise ValueError('审片镜头必须连续')
                issues.extend(_measure(scene,info['fps'],stream))
                pos=scene['timing']['end_frame']
            if pos!=info['frames'] or proc.stdout.read(1) or proc.wait()!=0:
                raise ValueError('逐帧审片解码失败或帧数不匹配')
        finally:
            if proc.poll() is None:
                proc.kill()
    return issues


def repair(info,issues):
    """A deliberate pause or flash must not be automatically erased."""
