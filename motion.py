"""Bounded object motion. Work in one parent's coordinate system and shot progress."""
from __future__ import annotations

import math

import art


_FIELDS = {
    'keys': {'frames'}, 'orbit': {'center', 'degrees'}, 'slide': {'from'},
    'pop': set(), 'pulse': set(), 'trace': set(),
}
_ENTRIES = ('pop', 'slide', 'trace')


def _num(x, lo, hi):
    return type(x) in (int, float) and lo <= x <= hi


def _pair(x):
    return isinstance(x, list) and len(x) == 2


def _interval(x):
    return _pair(x) and all(_num(v, 0, 1) for v in x) and x[0] < x[1]


def validate(node, loc='节点'):
    """Validate motion data and return its maximum multiplier, excluding scale and grow."""
    if 'motion' not in node:
        return 1
    spec = node['motion']
    kind = spec.get('type') if isinstance(spec, dict) else None
    if not isinstance(kind, str) or kind not in _FIELDS:
        raise ValueError(f'{loc}.motion.type 可选 ' + '、'.join(_FIELDS))
    if set(spec) - {'type', 'cue', 'part', 'window'} - _FIELDS[kind] or _FIELDS[kind] - set(spec):
        raise ValueError(f'{loc} 请检查 {kind} 参数，见 ACTIONS.md')
    if 'cue' in spec:
        cue = spec['cue']
        if not (_pair(cue) and all(type(v) is int for v in cue) and 1 <= cue[0] <= cue[1] <= 40):
            raise ValueError(f'{loc}.motion.cue 要用本镜字幕编号 [首条,末条]，从 1 开始，最多 40 条')
        for key in ('part', 'window'):
            if key in spec and not _interval(spec[key]):
                raise ValueError(f'{loc}.motion.{key} 应为 0 到 1 内递增的两个数')
    elif 'part' in spec or 'window' in spec:
        raise ValueError(f'{loc}.motion.part 和 window 只用于已指定 cue 的动作')
    if kind == 'keys':
        frames = spec['frames']
        if not isinstance(frames, list) or not 2 <= len(frames) <= 24:
            raise ValueError(f'{loc} 关键帧需要 2 至 24 项')
        last = -1
        maximum = 0
        for row in frames:
            if (not isinstance(row, list) or not 3 <= len(row) <= 5 or not _num(row[0], 0, 1)
                    or not last < row[0] or not all(_num(v, -4096, 4096) for v in row[1:3])
                    or len(row) > 3 and not _num(row[3], .01, 8)
                    or len(row) > 4 and not _num(row[4], -3600, 3600)):
                raise ValueError(f'{loc} 关键帧应按时间递增，格式为 [进度,横向偏移,纵向偏移,倍率,转角增量]')
            last = row[0]
            maximum = max(maximum, row[3] if len(row) > 3 else 1)
        if frames[0][0] != 0 or last != 1:
            raise ValueError(f'{loc} 关键帧须从 0 开始，到 1 结束')
        return maximum
    if kind in ('orbit', 'slide'):
        field = 'center' if kind == 'orbit' else 'from'
        pair = spec[field]
        if not _pair(pair) or not all(_num(v, -4096, 4096) for v in pair):
            raise ValueError(f'{loc}.motion.{field} 应为一对坐标，范围为 ±4096')
        if kind == 'orbit' and not _num(spec['degrees'], -3600, 3600):
            raise ValueError(f'{loc}.motion.degrees 应在 -3600 到 3600 度之间')
    if kind == 'trace' and node.get('op') not in ('line', 'arrow', 'arc', 'curve'):
        raise ValueError(f'{loc} 逐步描线仅支持 line、arrow、arc、curve')
    return {'pop': 1.08, 'pulse': 1.16}.get(kind, 1)


def _walk(nodes):
    for node in nodes:
        if 'motion' in node:
            yield node
        if node.get('op') == 'group':
            yield from _walk(node['children'])


def span(tm):
    """Last moving frame, relative to the shot. A directed hold repeats that pose."""
    return tm['end_frame'] - tm['start_frame'] - 1 - tm.get('hold_frames', 0)


def bind(scene, tm=None, cues=None, fps=24):
    """Bind caption numbers in expanded diagrams. Before speech, estimate equal intervals."""
    if 'draw' not in scene:
        return
    count = None
    loc = f"第 {scene.get('number', '?')} 镜"
    for node in _walk(scene['draw']):
        validate(node, loc)
        spec = node['motion']
        if 'cue' not in spec:
            continue
        if count is None:
            if cues:
                count = len(cues)
            else:
                from plan import split_lines
                lines = scene.get('captions')
                text = scene.get('text')
                if lines and not isinstance(lines, list) or not lines and not isinstance(text, str):
                    raise ValueError(f'{loc} 绑定动作需要口播或字幕')
                count = len(lines or split_lines(text))
        first, last = spec['cue']
        if last > count:
            raise ValueError(f'{loc} 只有 {count} 条字幕，无法绑定第 {last} 条，请检查 motion.cue')
        if cues:
            # Retain the subtitle window in continuous time, aligned to the frame
            # convention in cut.frames. Clip trailing silent margins to the last frame.
            length = max(1, span(tm))
            a = max(0, (cues[first-1]['start'] * fps - tm['start_frame']) / length)
            b = min(1, (cues[last-1]['end'] * fps - tm['start_frame']) / length)
        else:
            a, b = (first-1)/count, last/count
        lo, hi = spec.get('part', [0, 1])
        a, b = a + (b-a)*lo, a + (b-a)*hi
        if not 0 <= a < b <= 1:
            raise ValueError(f'{loc} 动作没有可用时长，请检查字幕和镜头长度')
        # Replace, never update the source dict shared by symbols or duplicate placements.
        node['motion'] = dict(spec, window=[a, b])


def window(node):
    spec = node.get('motion')
    if spec and 'window' in spec:
        return tuple(spec['window'])
    return node.get('at', 0), node.get('until', 1)


def visible(node, p):
    if p < node.get('at', 0) or p >= node.get('off', 2):
        return False
    spec = node.get('motion')
    return not (spec and spec['type'] in _ENTRIES and p < window(node)[0])


def _progress(node, p):
    a, b = window(node)
    return max(0, min(1, (p-a)/(b-a)))


def progress(node, p):
    u = _progress(node, p)
    return u if node.get('ease') == 'linear' else art.ease(u)


def _frame(row):
    return row[1], row[2], row[3] if len(row) > 3 else 1, row[4] if len(row) > 4 else 0


def _keys(frames, u, linear):
    prev = frames[0]
    for current in frames[1:]:
        if u <= current[0]:
            f = (u-prev[0]) / (current[0]-prev[0])
            if not linear:
                f = art.ease(f)
            return tuple(a + (b-a)*f for a, b in zip(_frame(prev), _frame(current)))
        prev = current
    return _frame(prev)


def pose(node, p):
    """Return absolute (x,y,scale,turn) in the parent's space. Clamp outside the action."""
    u = progress(node, p)
    x = node.get('x', 0) + node.get('dx', 0)*u
    y = node.get('y', 0) + node.get('dy', 0)*u
    scale = node.get('scale', 1)*(1+(node.get('grow', 1)-1)*u)
    angle = node.get('turn', 0) + node.get('spin', 0)*u
    spec = node.get('motion')
    if not spec:
        return x, y, scale, angle
    kind = spec['type']
    if kind == 'keys':
        dx, dy, factor, turn = _keys(spec['frames'], _progress(node, p), node.get('ease') == 'linear')
        x, y, scale, angle = x+dx, y+dy, scale*factor, angle+turn
    elif kind == 'orbit':
        cx, cy = spec['center']
        theta = math.radians(spec['degrees']*u)
        c, s = math.cos(theta), math.sin(theta)
        x, y = cx+(x-cx)*c-(y-cy)*s, cy+(x-cx)*s+(y-cy)*c
    elif kind == 'slide':
        dx, dy = spec['from']
        x, y = x+dx*(1-u), y+dy*(1-u)
    elif kind == 'pop':
        scale *= .04 + 1.04*art.ease(u/.68) if u < .68 else 1.08-.08*art.ease((u-.68)/.32)
    elif kind == 'pulse':
        scale *= 1+.16*math.sin(math.pi*u)**2
    return x, y, scale, angle


def trace(points, u):
    """Reveal a polyline in proportion to arc length, preserving the moving tip."""
    if u <= 0:
        return []
    if u >= 1:
        return points
    lengths = [abs(b-a) for a, b in zip(points, points[1:])]
    target = sum(lengths) * u
    result = [points[0]]
    for a, b, length in zip(points, points[1:], lengths):
        if length <= 0:
            continue
        if target <= length:
            result.append(a + (b-a)*(target/length))
            break
        target -= length
        result.append(b)
    return result if len(result) > 1 else []
