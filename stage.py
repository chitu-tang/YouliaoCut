"""Build one diagram from reusable parts, without flattening them into pictures."""
from __future__ import annotations

import math

import components
import diagram
import motion

_LAYOUTS = {
    'stack': ('上下对照', ('上下', '上下两排', '上面和下面', '上排', '下排', '上下对比')),
    'focus': ('主体和细节', ('特写', '放大', '局部', '细节', '侧栏', '图解', '剖面', '剖开', '拆解')),
    'compare': ('并排对照', ('对比', '比较', '并排', '两边', '差别', '对照', '不同', '左右')),
    'chain': ('变化链', ('导致', '变成', '逐步', '依次', '因果', '过程', '结果', '形成', '接着', '步骤')),
    'ensemble': ('同场演示', ('同场', '协作', '互动', '配合', '一起', '相遇', '共同', '同框')),
}
_COLORS = ('gold', 'mint', 'coral', 'cream')
_SHAPES = ('draw', 'use', 'component')


def _select(query, spec, parts):
    wanted = spec.get('layout', 'auto')
    inset = any('component' in p for p in parts)
    allowed = {'compare', 'focus'} if inset else set(_LAYOUTS)
    if len(parts) > 2:
        if inset:
            raise ValueError('副画面内置组件只适用于两件并排或主体加侧栏，以便看清文字')
        allowed.discard('stack')
        if len(parts) > 3:
            allowed.discard('compare')
    if 'spot' in spec:
        if wanted not in ('auto', 'focus'):
            raise ValueError('局部圈选 spot 只能搭配 focus 或 auto')
        return 'focus', '有指定的局部观察点，将它连到右侧细节'
    if wanted != 'auto':
        if not isinstance(wanted, str) or wanted not in allowed:
            raise ValueError('请按本镜件数选择 stage.layout，可选 ' + '、'.join(sorted(allowed)))
        return wanted, '按本镜要求使用' + _LAYOUTS[wanted][0]
    matches = {k: [w for w in words if w in query]
               for k, (_, words) in _LAYOUTS.items() if k in allowed}
    best = max(matches, key=lambda k: sum(len(w) for w in matches[k]))
    if matches[best]:
        return best, '画面描述含“' + '、'.join(matches[best]) + '”，采用' + _LAYOUTS[best][0]
    if inset:
        return 'focus', '有内置副画面，分开呈现主体和解释'
    return 'ensemble', '没有明确的比较或因果提示，保留同场位置关系'


def _text(s, field, maximum):
    if not isinstance(s, str) or not s.isprintable() or not s.strip() or len(s) > maximum:
        raise ValueError(f'{field} 需要 1 到 {maximum} 字的单行短句')
    return s.strip()


def _shape(nodes):
    return any(_shape(n['children']) if n['op'] == 'group'
               else n['op'] not in ('text', 'tag') for n in nodes)


def _expanded(node, symbols):
    # This pass expands just one drawing, never a nested visual request. Respect
    # the main engine's recursion, node and point limits before traversing it.
    data = {'scenes': [{'draw': [node]}], 'symbols': symbols}
    scene = diagram.expand(data)['scenes'][0]
    diagram.validate(scene)
    return scene['draw'][0]


def _rebase(n):
    # Absolute points with a large opposite group offset give very loose bounds.
    if 'points' in n and not set(n).intersection({'x', 'y', 'turn', 'spin', 'scale', 'flip', 'grow'}):
        return dict(n, points=[[x-960, y-470] for x, y in n['points']])
    return dict(n, x=n.get('x', 0)-960, y=n.get('y', 0)-470)


def _local(p, symbols):
    """Keep use references intact for library attribution and cross-shot links."""
    valid = {*_SHAPES, 'label', 'at', 'until', 'motion', 'params'}
    if (set(p) - valid or sum(key in p for key in _SHAPES) != 1 or
            ('params' in p and 'component' not in p)):
        raise ValueError('每件只能选 use、draw、component 之一，只有 component 搭配 params')
    if 'use' in p:
        node = dict(op='use', name=p['use'])
    elif 'draw' in p:
        node = dict(op='group', children=p['draw'])
    else:
        nodes = components.draw(p['component'], p.get('params'))
        # Rebase the full diagram on its content area, saving one nesting level.
        children = [_rebase(n) for n in nodes]
        node = dict(op='group', children=children)
    expanded = _expanded(node, symbols)['children']
    if 'component' in p:
        source = [n for k in ('left', 'right', 'picture') for n in p['params'].get(k, [])]
        art = bool(source) and _shape(_expanded(dict(op='group', children=source), symbols)['children'])
    else:
        art = _shape(expanded)
    return node, expanded, art


def _base(n):
    """Symmetric local half-extents, including off-centre line work."""
    op = n['op']
    if op == 'group':
        return _measure(n['children'])
    if op in ('text', 'tag'):
        s = n.get('size', 62)
        pad = s*.7 if op == 'tag' else n.get('width', 3)
        return min(n.get('maxw', 1500), len(n['text'])*s*1.15)/2+pad, s*.83+4, 1
    if 'points' in n:
        x, y = (max(abs(pt[j]) for pt in n['points']) for j in (0, 1))
    elif 'r' in n:
        x = y = n['r']
    else:
        x, y = n['w']/2, n['h']/2
    pen = n.get('width', 8)
    pad = max(24, 3.3*pen) if op == 'arrow' else pen/2
    return x+pad, y+pad, 1


def _extents(n, w, h):
    """Separate parent-space travel from scalable ink. Bounds span *all*
    keyframes and do not depend on the duration of a particular narration."""
    spec = n.get('motion', {})
    frames = spec.get('frames', [])
    x, y = n.get('x', 0), n.get('y', 0)
    dx, dy = n.get('dx', 0), n.get('dy', 0)
    if spec.get('type') == 'orbit':
        cx, cy = spec['center']
        radius = max(math.hypot(x-cx, y-cy), math.hypot(x+dx-cx, y+dy-cy))
        ax, ay = abs(cx)+radius, abs(cy)+radius
    else:
        fx, fy = spec.get('from', [0, 0])
        ax = max(abs(x), abs(x+dx)) + max([abs(fx)]+[abs(f[1]) for f in frames])
        ay = max(abs(y), abs(y+dy)) + max([abs(fy)]+[abs(f[2]) for f in frames])
    if n['op'] not in ('circle', 'arc', 'sector', 'text', 'tag'):
        if n.get('spin') or any(len(f) == 5 and f[4] for f in frames):
            w = h = math.hypot(w, h)
        elif n.get('turn'):
            angle = math.radians(n['turn'])
            c, s = abs(math.cos(angle)), abs(math.sin(angle))
            w, h = c*w+s*h, s*w+c*h
    q = n.get('scale', 1) * max(1, n.get('grow', 1)) * motion.validate(n)
    return ax, ay, w*q, h*q, q


def _measure(nodes):
    w = h = peak = 0
    for n in nodes:
        a, b, k = _base(n)
        dx, dy, x, y, q = _extents(n, a, b)
        w, h, peak = max(w, dx+x), max(h, dy+y), max(peak, q*k)
    return w, h, peak


def _slots(layout, parts, heading):
    """Each box holds ink, its label and its complete entrance path."""
    count = len(parts)
    top = 258 if heading else 150
    boxes = []
    horizontal = layout in ('compare', 'chain', 'ensemble')
    if horizontal:
        gap = {'compare': 90, 'chain': 146, 'ensemble': 36}[layout]
        span = (1710+gap)/count
        for i in range(count):
            left = 105+i*span
            boxes.append((left, top, left+span-gap, 815, False))
    else:
        if layout == 'focus':
            boxes.append((105, top, 955, 815, False))
        start = len(boxes)
        n = count-start
        step = (815-top+20)/n
        for i in range(n):
            y = top+i*step
            boxes.append((1070 if start else 105, y, 1815, y+step-20, n > 1))
    align = any('label' in p for p in parts)
    for p, (a, b, c, d, side) in zip(parts, boxes):
        label = None
        if align and not side:
            label = [round((a+c)/2), round(d-39), math.floor(c-a-20)]
            d -= 89
        elif side and align:
            span = min(465, int((c-a)*.54))
            label = [round(c-span/2), round((b+d)/2), span-12]
            c -= span+10
        yield [round(a), round(b), round(c), round(d)], label


def _timing(part, i, layout):
    if any(k in part for k in ('at', 'until', 'motion')):
        timing = {k: part[k] for k in ('at', 'until', 'motion') if k in part}
    elif i == 0:
        return {}
    else:
        t = round(i * (.15 if layout == 'chain' else .105), 3)
        offset = [28, 0] if layout in ('compare', 'focus') else [0, 21]
        timing = {'at': t, 'until': round(t+.16, 3), 'motion': {'type': 'slide', 'from': offset}}
    a, b = timing.get('at', 0), timing.get('until', 1)
    if type(a) not in (int, float) or type(b) not in (int, float) or not 0 <= a < b <= 1:
        raise ValueError('组合物件需要 0 ≤ at < until ≤ 1')
    motion.validate(dict(op='group', **timing))
    if timing.get('motion', {}).get('type') == 'orbit':
        raise ValueError('请将绕转放入该件 draw 内，绕局部圆心运动，避免跨出自动插图框')
    return timing


def _sync(timing, arrow=False):
    """Labels follow entrances. A causal link starts before its target arrives."""
    m = timing.get('motion', {})
    action = {'type': 'trace'} if arrow else {'type': 'slide', 'from': [0, 10]}
    if 'cue' in m:
        a, b = m.get('part', [0, 1])
        return {'motion': dict(action, cue=m['cue'], part=[a, a+(b-a)*.45])}
    a = timing.get('at', 0)
    start = max(0, a-.13) if arrow else a
    return {'at': start, 'until': min(1, start+.16), 'motion': action}


def _rule(pts, timing=None, arrow=False):
    sync = _sync(timing or {}, True)
    return dict(op='arrow' if arrow else 'line', points=pts,
                width=7 if arrow else 4, stroke='gold' if arrow else '#79A4BE', **sync)


def _links(layout, details, spot):
    boxes = [p['box'] for p in details]
    if layout in ('chain', 'compare'):
        for a, b in zip(details, details[1:]):
            x, y = a['box'][2], a['center'][1]
            end = b['box'][0]
            if layout == 'chain':
                start = a['center'][0] + a['extent'][0] + 33
                stop = b['center'][0] - b['extent'][0] - 33
                yield _rule([[start, y], [stop, y]], b['timing'], True)
            else:
                mid = (x+end)/2
                yield _rule([[mid, a['box'][1]+30], [mid, a['box'][3]-30]])
    elif layout == 'stack':
        y = (boxes[0][3]+boxes[1][1])/2
        yield _rule([[185, y], [1735, y]])
    elif layout == 'focus':
        # If the author identifies an exact feature, surround it. Otherwise
        # connect at the silhouette, without inventing a point of observation.
        first = details[0]
        cx, mid = first['center']
        start = cx + first['extent'][0] + 25
        if spot:
            cx, mid = spot
            start = cx + 28
            yield dict(op='circle', x=cx, y=mid, r=27, fill='none', stroke='ink', width=8)
            yield dict(op='circle', x=cx, y=mid, r=25, fill='none', stroke='gold', width=5)
        elbow = (boxes[0][2]+boxes[1][0])/2
        for p in details[1:]:
            x, y = p['center']
            stop = x - p['extent'][0] - 25
            points = [[start, mid], [elbow, mid], [elbow, y], [stop, y]]
            if spot:
                yield dict(_rule(points, p['timing']), stroke='ink', width=9)
            yield dict(_rule(points, p['timing']), stroke='gold' if spot else '#79A4BE')
            yield dict(op='circle', x=stop, y=y, r=7, fill='mint', **_sync(p['timing']))


def compose(spec, query, symbols):
    """Return ordinary draw nodes and a serializable account of the arrangement."""
    if not isinstance(spec, dict) or set(spec) - {'parts', 'layout', 'heading', 'back', 'front', 'same_scale', 'spot'}:
        raise ValueError('请检查 stage 的字段，见 STAGE.md')
    parts = spec.get('parts')
    if (not isinstance(parts, list) or not 2 <= len(parts) <= 4 or
            any(not isinstance(p, dict) for p in parts)):
        raise ValueError('stage.parts 请给 2 至 4 件物体')
    if not isinstance(query, str) or not query.strip():
        raise ValueError('请用 visual.query 描述画面关系')
    layout, reason = _select(query, spec, parts)
    same = spec.get('same_scale', False)
    if type(same) is not bool:
        raise ValueError('stage.same_scale 需要布尔值')
    for field in ('back', 'front'):
        if field in spec and not isinstance(spec[field], list):
            raise ValueError(f'stage.{field} 需要图形数组')
    heading = _text(spec['heading'], 'stage.heading', 19) if 'heading' in spec else ''
    details, nodes, ink = [], [], []
    for i, (part, (rect, label)) in enumerate(zip(parts, _slots(layout, parts, heading))):
        node, expanded, art = _local(part, symbols)
        timing = _timing(part, i, layout)
        x0, y0, x1, y1 = rect
        center = [round((x0+x1)/2), round((y0+y1)/2)]
        w, h, peak = _measure(expanded)
        dx, dy, w, h, q = _extents(dict(op='group', **timing), w, h)
        ink.append((dx, dy, w, h))
        room_x = (x1-x0)/2-8-dx
        room_y = (y1-y0)/2-8-dy
        scale = min(5, 8/(peak*q), room_x/max(1, w), room_y/max(1, h))
        if scale < .01:
            raise ValueError(f'第 {i+1} 件动作或图形超出插图框，请减小位移或改为独立 draw')
        details.append(dict(use=part.get('use'), component=part.get('component'),
                            label=_text(part['label'], 'label', 9) if 'label' in part else '',
                            center=center, box=rect, caption=label, timing=timing, illustration=art,
                            scale=math.floor(scale*100000)/100000))
        nodes.append(node)
    if same:
        limit = min(d['scale'] for d in details)
        for d in details:
            d['scale'] = limit
    for d, (dx, dy, w, h) in zip(details, ink):
        d['extent'] = [math.ceil(dx+d['scale']*w), math.ceil(dy+d['scale']*h)]
        if d['caption'] and layout == 'stack':
            # Put the picture and label close together when both rows are narrow.
            gap = max(0, d['box'][2]-d['center'][0]-d['extent'][0]-50)
            d['center'][0] += gap//2
            d['caption'][0] -= gap//2
    spot = None
    if 'spot' in spec:
        value = spec['spot']
        first = details[0]
        if (first['timing'] or first['component'] or not isinstance(value, list) or len(value) != 2
                or any(type(v) not in (int, float) or not -4096 <= v <= 4096 for v in value)):
            raise ValueError('spot 使用第一个静止插图内的局部坐标 [x,y]')
        spot = [round(c+v*first['scale']) for c, v in zip(first['center'], value)]
        if any(abs(c-s) > edge for c, s, edge in zip(first['center'], spot, first['extent'])):
            raise ValueError('spot 在第一个插图框以外，请检查局部坐标')
        first['spot'] = spot
    draw = list(spec.get('back', []))
    for node, d in zip(nodes, details):
        d['node'] = len(draw)
        x, y = d['center']
        draw.append(dict(node, x=x, y=y, scale=d['scale'], **d['timing']))
    draw.extend(_links(layout, details, spot))
    if heading:
        draw.append(dict(op='text', x=960, y=191, size=80, maxw=1600, text=heading,
                         fill='cream', stroke='ink', width=3))
    for i, d in enumerate(details):
        if d['label']:
            x, y, w = d['caption']
            draw.append(dict(op='text', x=x, y=y, text=d['label'], size=57, maxw=w,
                             fill=_COLORS[i], stroke='ink', width=2, **_sync(d['timing'])))
    draw.extend(spec.get('front', []))
    # Validate the combined budget too, including user-supplied foreground and background.
    compiled = diagram.expand(dict(scenes=[dict(draw=draw)], symbols=symbols))['scenes'][0]
    diagram.validate(compiled)
    return draw, dict(layout=layout, reason=reason, parts=details,
                      illustration=any(d['illustration'] for d in details))
