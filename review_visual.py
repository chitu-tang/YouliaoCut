"""Audit visible diagram labels on the expanded timeline. No OCR or model calls.

Geometry is in the 1920 × 1080 drawing space. Pixel probes re-paint layers
using the same poses and fonts as the compositor. The caller verifies the
encoded movie a second time and decides whether to retain a proposed edit.
"""
from __future__ import annotations

import cmath
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math

from PIL import Image, ImageChops, ImageDraw, ImageColor, ImageStat

import art
import diagram
import motion

_MIN = 40
_GOAL = 44
_LABELS = ('text', 'tag')


@lru_cache(maxsize=4096)
def _metrics(msg, size, width, tag, stroke):
    font = art.font(art.fit(msg, size, width))
    l, t, r, b = font.getbbox(msg, anchor='mm')
    x, y = (r-l)/2, (b-t)/2
    if tag:
        x += font.size*.65
        y = max(font.size*.76, y+font.size*.25)
    else:
        x += stroke
        y += stroke
    return font.size, math.ceil(x), math.ceil(y)


@dataclass
class Label:
    node: dict
    path: tuple
    center: complex
    scale: float
    axis: complex
    mirror: bool
    moving: bool
    index: int
    font: int
    rect: tuple


def _box(node, center, scale):
    # diagram._letter always draws upright, even under a rotated ancestor.
    size = min(260, max(9, round(node.get('size', 62)*scale)))
    width = min(1850, round(node.get('maxw', 1500)*scale))
    stroke = min(24, max(1, round(node.get('width', 3)*scale))) if diagram._color(node.get('stroke', 'none')) else 0
    font, w, h = _metrics(node['text'], size, width, node['op']=='tag', stroke)
    x, y = diagram._xy(center)
    return font, (x-w, y-h, x+w, y+h)


def _samples(scene, fps):
    tm = scene['timing']
    start, end = tm['start_frame'], tm['end_frame']
    last = end-start-1
    first = scene.get('transition_frames', 0)
    stop = last - math.ceil(scene.get('fade_out', 0)*fps)
    if stop < first:
        return []
    frames = {first+round((stop-first)*i/10) for i in range(11)}
    for cue in scene.get('cues', []):
        frames.add(round((cue['start']+cue['end'])*fps/2)-start)

    def visit(nodes):
        for node in nodes:
            if node['op']=='group':
                visit(node['children'])
            if node['op'] not in (*_LABELS, 'group'):
                continue
            a, b = motion.window(node)
            c = min(1, node.get('off', 1))
            frames.update((math.ceil(b*last), math.ceil(c*last)-1,
                           round((a+c)*last/2), round((b+c)*last/2)))
    visit(scene['draw'])
    result = sorted(x for x in frames if first<=x<=stop)
    return result if len(result)<=64 else [result[round(i*(len(result)-1)/63)] for i in range(64)]


def _frame(scene, fps, j):
    tm = scene['timing']
    frame = tm['start_frame']+j
    p = j/max(1, tm['end_frame']-tm['start_frame']-1)
    leaves, labels = [], {}

    def walk(nodes, path=(), origin=0j, axis=1+0j, mirror=False, entering=False):
        for i, n in enumerate(nodes):
            if not motion.visible(n, p):
                continue
            x, y, z, angle = motion.pose(n, p)
            center = origin + axis*complex(-x if mirror else x, y)
            factor = axis*cmath.rect(z, math.radians(-angle if mirror else angle))
            flipped = mirror ^ n.get('flip',False)
            name = path+(i,)
            kind = n.get('motion', {}).get('type')
            entry = entering or (kind in ('slide','pop') and motion.progress(n,p)<.94)
            if n['op']=='group':
                walk(n['children'], name, center, factor, flipped, entry)
            else:
                if n['op'] in _LABELS:
                    labels[name] = Label(n, name, center, abs(factor), axis, mirror, entry,
                                         len(leaves), *_box(n,center,abs(factor)))
                leaves.append((n,center,factor,flipped))
    walk(scene['draw'])
    reserved = []
    if scene.get('channel'):
        reserved.append(('logo', (65,54,65+art.logo(scene['channel']).width,123)))
    for cue in scene.get('cues', []):
        if cue['start']<=frame/fps<cue['end']:
            msg = cue['text']
            key = next((k for k in scene.get('emphasis', []) if k and k in msg),'')
            begin = cue['start']+(cue['end']-cue['start'])*max(0,msg.find(key))/max(1,len(msg))
            step = max(0,min(6,round((frame/fps-begin)*20))) if key else 0
            box = art.caption_img(msg,key,step).getbbox()
            if box:
                l,t,r,b = box
                reserved.append(('caption',(l+45,t+856,r+45,b+856)))
            break
    return dict(labels=labels, leaves=leaves, reserved=reserved, p=p, frame=frame, t=j/fps)


def _over(a, b, gap=0):
    return (min(a[2],b[2])-max(a[0],b[0])+gap,
            min(a[3],b[3])-max(a[1],b[1])+gap)


def _inside(box, pad=0):
    x,y,r,b = box
    return x>=pad and y>=pad and r<art.W-pad and b<art.H-pad


def _rgb(color):
    return ImageColor.getrgb(diagram._color(color))


def _light(color):
    r,g,b = _rgb(color)
    return round(.299*r+.587*g+.114*b)


def _probe(scene, state, label, patch=None):
    """Measure later-layer occlusion and the median luma gap at core strokes.

    Draw later layers over both black and white. Their difference gives a
    transmittance mask even for later shapes matching the lettering colour.
    """
    node = dict(label.node, **(patch or {}))
    delta = complex(node.get('x',0)-label.node.get('x',0),node.get('y',0)-label.node.get('y',0))
    center = label.center + label.axis*(-delta.conjugate() if label.mirror else delta)
    _, box = _box(node, center, label.scale)
    if not _inside(box):
        return None
    l,t,r,b = box
    size = r-l+1, b-t+1
    shift = complex(l,t)
    core = Image.new('RGB',size,'black')
    plain = dict(node, op='text', color='#FFFFFF', stroke='none')
    diagram._letter(ImageDraw.Draw(core),plain,center-shift,label.scale)
    ink = core.getchannel(0).point([0]*180+[255]*76)
    total = ink.histogram()[255]
    if total<8:
        return None

    def paint(image, rows):
        if rows:
            nodes = [item[0] for item in rows]
            poses = {id(n):(c-shift,a,m) for n,c,a,m in rows}
            diagram._paint(ImageDraw.Draw(image),nodes,state['p'],poses=poses)
        return image

    front = state['leaves'][label.index+1:]
    if front:
        dark = paint(Image.new('RGB',size,'black'),front)
        light = paint(Image.new('RGB',size,'white'),front)
        visible = ImageChops.multiply(ink,ImageChops.difference(dark,light).getchannel(0))
    else:
        visible = ink
    loss = 1-visible.histogram()[255]/total
    if loss>.35:
        return loss, None
    tag = node['op']=='tag'
    fg = _light(node.get('color','ink' if tag else node.get('fill','cream')))
    if tag:
        gap = abs(fg-_light(node.get('fill','gold')))
    elif node.get('stroke','none')!='none' and node.get('width',3)*label.scale>=2:
        # A strong halo suffices even if the flat fill matches the background.
        gap = abs(fg-_light(node['stroke']))
        if gap>=52:
            return loss, gap
        gap = None
    else:
        gap = None
    if gap is None:
        bg = (Image.new('RGB',size,diagram._color(scene['bg'])) if 'bg' in scene
              else art.sky(scene.get('palette',0)).crop((l,t,r+1,b+1)))
        under = paint(bg,state['leaves'][:label.index]).convert('L')
        distance = under.point([abs(i-fg) for i in range(256)])
        gap = ImageStat.Stat(distance,visible).median[0]
    return loss, gap


def _contest(state, rect, path, gap=0):
    for code,box in state['reserved']:
        w,h = _over(rect,box,gap)
        if min(w,h)>0:
            yield code, w,h
    for k,other in state['labels'].items():
        if path==k or (gap and other.moving):
            continue
        w,h = _over(rect,other.rect,gap)
        if min(w,h)>0 and (gap or min(w,h)>3):
            yield 'overlap',w,h


def _protected(scene, path):
    return any(tuple(prefix)==path[:len(prefix)] for prefix in scene.get('protected', []))


def _check(scene, states):
    found, tracks = {}, defaultdict(list)
    shot = scene['number']

    def record(code, state, label, detail, severity='warn', weight=1):
        k = (label.path,code)
        if k in found and weight<=found[k][0]:
            return
        path = '.'.join(map(str,label.path))
        item = dict(key=f'visual_{code}:{shot}:{path}', code='visual_'+code, shot=shot,
                    frame=state['frame'], path=list(label.path), rect=list(label.rect),
                    message='“'+label.node['text']+'”'+detail, severity=severity, fix='', patch={})
        found[k] = weight,item

    for state in states:
        seen = []
        for path,label in state['labels'].items():
            if label.moving:
                continue
            tracks[path].append((state,label))
            x,y,r,b = label.rect
            excess = max(0,-x,-y,r-art.W+1,b-art.H+1)
            if excess:
                record('edge',state,label,f'越出画布最多 {excess} 像素','error',excess)
            if label.font<_MIN:
                record('small',state,label,f'有效字号 {label.font} 像素，低于本片参考值 {_MIN}',weight=_MIN-label.font)
            for code,box in state['reserved']:
                w,h = _over(label.rect,box)
                if min(w,h)>0:
                    name = '字幕' if code=='caption' else '署名'
                    record(code,state,label,f'与{name}框相交 {w} × {h} 像素','error',w*h)
            for prev in seen:
                w,h = _over(label.rect,prev.rect)
                if min(w,h)>3:
                    loser,other = (label,prev) if not _protected(scene,path) else (prev,label)
                    record('overlap',state,loser,f"与“{other.node['text']}”文字框相交 {w} × {h} 像素",'error',w*h)
            seen.append(label)
    probes = {}
    for path,track in tracks.items():
        samples = [track[i] for i in sorted({0,len(track)//2,len(track)-1})]
        probes[path] = samples
        for state,label in samples:
            if any(code=='overlap' for code,_,_ in _contest(state,label.rect,path)):
                continue
            measured = _probe(scene,state,label)
            if not measured:
                continue
            loss,gap = measured
            if loss>.35:
                record('hidden',state,label,f'约 {round(loss*100)}% 核心笔画像素被后层覆盖','error',loss)
            elif gap<52:
                record('contrast',state,label,f'文字与底色亮度差约 {gap}/255，低于参考值 52',weight=52-gap)
    return [v[1] for v in found.values()], tracks, probes


def _options(track, codes):
    """Only adjust the label. Do not move its parent, callout line or symbol."""
    _,first = track[0]
    node = first.node
    patch = {}
    if 'contrast' in codes:
        if node['op']=='tag':
            patch['color'] = 'out' if _light(node.get('fill','gold'))>128 else 'white'
        else:
            patch.update(stroke='out' if _light(node.get('color',node.get('fill','cream')))>128 else 'white',
                         width=min(12,max(2,math.ceil(3/first.scale))))
    if 'small' in codes:
        scale = min(l.scale for s,l in track)
        target = math.ceil(_GOAL/scale) if scale else 241
        if target<=240 and target>node.get('size',62):
            patch.update(size=target)
    x,y,r,b = _box(dict(node,**patch),first.center,first.scale)[1]
    v = b-y+16
    vx = max(0,20-x)+min(0,art.W-21-r)
    vy = max(0,20-y)+min(0,art.H-21-b)
    if 'caption' in codes:
        vy = min(vy,846-b)
    if 'logo' in codes:
        vy = max(vy,140-y)
    if patch:
        yield patch
    if codes.intersection({'edge','caption','logo','overlap','hidden'}) and node.get('motion',{}).get('type')!='orbit':
        moves = [(vx,vy)]+[(vx,vy+d) for d in (v,-v,1.5*v,-1.5*v,2*v,-2*v)]
        moves += [(d,vy) for d in (r-x+22,x-r-22,80,-80,144,-144)]
        for dx,dy in moves:
            if abs(complex(dx,dy))>205 or not (dx or dy):
                continue
            local = complex(dx,dy)/first.axis
            px = round(node.get('x',0)+(-local.real if first.mirror else local.real),3)
            py = round(node.get('y',0)+local.imag,3)
            if max(abs(px),abs(py))<=4096:
                yield dict(patch,x=px,y=py)


def _candidate(track, patch):
    boxes = []
    for state,label in track:
        node = dict(label.node, **patch)
        dx = node.get('x',0)-label.node.get('x',0)
        dy = node.get('y',0)-label.node.get('y',0)
        center = label.center+label.axis*complex(-dx if label.mirror else dx,dy)
        size,rect = _box(node,center,label.scale)
        # A small starting scale must not balloon an animated title at its peak.
        if 'size' in patch and size>max(66,label.font*1.45):
            return []
        if (size<_MIN or not _inside(rect,6)
                or any(_contest(state,rect,label.path,6))):
            return []
        boxes.append(rect)
    return boxes


def inspect(info, media):
    """Sample settled diagram labels. Per-label findings use stable paths."""
    results = []
    for scene in info['scenes']:
        if scene.get('kind')!='diagram':
            continue
        states = [_frame(scene,info['fps'],j) for j in _samples(scene,info['fps'])]
        findings,tracks,probes = _check(scene,states)
        bypath = defaultdict(list)
        for issue in findings:
            bypath[tuple(issue['path'])].append(issue)
        for path,items in bypath.items():
            if _protected(scene,path):
                continue
            track = tracks[path]
            for patch in _options(track,{item['code'][7:] for item in items}):
                boxes = _candidate(track,patch)
                if not boxes:
                    continue
                tests = [_probe(scene,s,l,patch) for s,l in probes[path]]
                if any(not test or test[0]>.20 or test[1]<52 for test in tests):
                    continue
                action = []
                if 'size' in patch:
                    action.append(f"字号调到 {patch['size']}")
                if 'color' in patch or 'stroke' in patch:
                    action.append('加强文字与底色对比')
                if 'x' in patch:
                    action.append(f"中心移至本层 ({patch['x']}, {patch['y']})")
                for issue in items:
                    issue.update(fix='，'.join(action),patch=patch)
                # Reserve the candidate rectangles for subsequent repairs.
                for (_,label),box in zip(track,boxes):
                    label.rect = box
                break
        results.extend(findings)
    return results


def repair(info, issues):
    """Apply our own proposals to an expanded, disposable timeline copy."""
    for issue in issues:
        if not issue['code'].startswith('visual_') or not issue.get('patch'):
            continue
        scene = info['scenes'][issue['shot']-1]
        if _protected(scene,tuple(issue['path'])):
            continue
        nodes = scene['draw']
        for i in issue['path']:
            node = nodes[i]
            nodes = node.get('children',[])
        if node['op'] in _LABELS:
            node.update(issue['patch'])
