"""Original, data-only illustrations. No project-supplied Python, paths or URLs."""
from __future__ import annotations

import cmath
from functools import lru_cache
import math
import re

from PIL import Image, ImageDraw

import art
import motion


COLORS = dict(gold=art.GOLD, mint=art.MINT, coral=art.CORAL, white='#FFFFFF',
              cream=art.CREAM, ink=art.INK, pale=art.PALE, out=art.OUT)
COMMON = set('op x y at until off dx dy turn spin scale grow flip ease motion'.split())
PAINT = {'fill', 'stroke', 'width'}
SHAPES = {
    'circle': {'r'}, 'rect': {'w', 'h', 'round'}, 'ellipse': {'w', 'h'},
    'sector': {'r', 'start', 'end'}, 'arc': {'r', 'start', 'end'},
    'poly': {'points'}, 'line': {'points'}, 'arrow': {'points'}, 'curve': {'points'},
    'text': {'text', 'size', 'maxw', 'color'}, 'tag': {'text', 'size', 'maxw', 'color'},
    'group': {'children'},
}
RULES = {
    'scale': (.01, 8), 'grow': (.01, 8), 'turn': (-3600, 3600), 'spin': (-3600, 3600),
    'at': (0, 1), 'until': (0, 1), 'off': (0, 1), 'width': (1, 96),
    'size': (10, 240), 'maxw': (20, 1920), 'r': (.5, 2000), 'round': (0, 1000),
    'w': (1, 4000), 'h': (1, 4000),
}


def _color(value):
    if not isinstance(value, str):
        raise ValueError('颜色须为名称或 #RRGGBB')
    if value.lower() in COLORS:
        return COLORS[value.lower()]
    if re.fullmatch(r'#[a-fA-F0-9]{6}', value):
        return value
    if value == 'none':
        return None
    raise ValueError(f'未知颜色 {value!r}，请用 #RRGGBB 或 DRAW.md 中的颜色')


def _number(value, key):
    lo, hi = RULES.get(key, (-4096, 4096))
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f'{key} 须在 {lo} 到 {hi} 之间')
    return value


@lru_cache(maxsize=4096)
def _missing(ch):
    f = art.font(48)
    return bytes(f.getmask(ch)) == bytes(f.getmask(chr(0x10FFFF)))


def missing_glyphs(text):
    """Report unique missing glyphs in display order for the bundled font."""
    return ''.join(ch for ch in dict.fromkeys(text) if not ch.isspace() and _missing(ch))


def expand(data):
    """Resolve local symbol references with hard budgets before any raster work."""
    if not isinstance(data, dict):
        raise ValueError('工程应为 JSON 对象')
    import visual
    data, _ = visual.design(data)
    out = dict(data)
    symbols = out.pop('symbols', {})
    if not isinstance(symbols, dict) or len(symbols) > 64:
        raise ValueError('symbols 须为至多含 64 个定义的对象')
    for name, nodes in symbols.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 64 or not isinstance(nodes, list) or not nodes:
            raise ValueError('symbols 需要 1 到 64 字的名字和非空图形数组')
    remaining = 0

    def resolve(items, depth=1, stack=()):
        nonlocal remaining
        if depth == 1:
            remaining = 320
        if depth > 6 or not isinstance(items, list) or not items:
            raise ValueError('请检查绘图树，须为非空数组，最多 6 层')
        remaining -= len(items)
        if remaining < 0:
            raise ValueError('绘图展开后每镜最多 320 个元素')
        result = []
        for element in items:
            if not isinstance(element, dict):
                raise ValueError('每个图形元素须是对象')
            node = dict(element)
            if node.get('op') == 'use':
                name = node.pop('name', None)
                if not isinstance(name, str) or name not in symbols:
                    raise ValueError(f'没有定义图形 {name!r}')
                if name in stack:
                    raise ValueError(f'symbols 出现循环引用 {name!r}')
                if set(node) - COMMON:
                    raise ValueError('use 只能指定 name 和通用变换、时间参数')
                node['op'] = 'group'
                node['children'] = resolve(symbols[name], depth+1, stack+(name,))
            elif node.get('op') == 'group':
                node['children'] = resolve(node.get('children'), depth+1, stack)
            result.append(node)
        return result

    if 'cover_draw' in data:
        out['cover_draw'] = resolve(data['cover_draw'])
    if isinstance(data.get('scenes'), list):
        out['scenes'] = [dict(s, draw=resolve(s['draw']))
                         if isinstance(s, dict) and 'draw' in s else s for s in data['scenes']]
        for number, scene in enumerate(out['scenes'], 1):
            if isinstance(scene, dict) and ('text' in scene or 'captions' in scene):
                motion.bind(dict(scene, number=number))
    return out


def validate(scene):
    """Bound the tree and all raster operations before starting synthesis."""
    if not isinstance(scene, dict):
        raise ValueError('diagram 须为对象')
    if 'bg' in scene and not _color(scene['bg']):
        raise ValueError('bg 不支持 none')
    _number(scene.get('palette', 0), 'palette')
    if type(scene.get('palette', 0)) is not int:
        raise ValueError('palette 须为整数')
    count = 0
    points = 0

    def visit(nodes, key, depth, maxscale):
        nonlocal count, points
        if not isinstance(nodes, list) or not nodes or depth > 6:
            raise ValueError(f'{key} 须为非空数组，绘图嵌套上限为 6 层')
        count += len(nodes)
        if count > 320:
            raise ValueError('单镜头绘图最多使用 320 个元素')
        for i, item in enumerate(nodes):
            loc = f'{key}[{i}]'
            op = item.get('op') if isinstance(item, dict) else None
            if not isinstance(op, str) or op not in SHAPES:
                raise ValueError(f'{loc} 缺少 op 或未知图形 {op!r}')
            extra = set(item) - COMMON - SHAPES[op] - (PAINT if op != 'group' else set())
            if extra:
                raise ValueError(f'{loc} {op} 不支持 {extra}')
            required = SHAPES[op] - {'size', 'maxw', 'color', 'round'}
            if op != 'group' and 'points' not in required and depth == 1:
                required = required | {'x', 'y'}
            missing = required.difference(item)
            if missing:
                raise ValueError(f'{loc} {op} 缺少 {missing}')
            for field, val in item.items():
                if field in ('fill', 'stroke', 'color'):
                    _color(val)
                elif field == 'ease':
                    if val not in ('linear', 'smooth'):
                        raise ValueError(f'{loc}.ease 须为 linear 或 smooth')
                elif field == 'flip':
                    if type(val) is not bool:
                        raise ValueError(f'{loc}.flip 须为 true 或 false')
                elif field not in ('op', 'children', 'points', 'text', 'motion'):
                    _number(val, field)
            if item.get('at', 0) >= min(item.get('until', 1), item.get('off', 2)):
                raise ValueError(f'{loc} 需要 at 小于 until 和 off')
            scale = maxscale * item.get('scale', 1) * max(1, item.get('grow', 1))
            scale *= motion.validate(item, loc)
            if scale > 8:
                raise ValueError(f'{loc} 组合缩放不可超过 8 倍')
            if op == 'group':
                visit(item['children'], loc + '.children', depth+1, scale)
            elif 'points' in required:
                pts = item['points']
                minimum = {'poly': 3, 'curve': 4}.get(op, 2)
                if not isinstance(pts, list) or not minimum <= len(pts) <= (4 if op == 'curve' else 256):
                    raise ValueError(f'{loc} {op} 的点数不正确')
                points += len(pts)
                if points > 4096:
                    raise ValueError('每个镜头的 points 总计最多 4096 个点')
                for point in pts:
                    if not isinstance(point, list) or len(point) != 2:
                        raise ValueError(f'{loc} 坐标点须为 [x,y]')
                    for val in point:
                        _number(val, 'points')
            elif op in ('text', 'tag'):
                msg = item['text']
                if not isinstance(msg, str) or not msg.strip() or not msg.isprintable() or len(msg) > 80:
                    raise ValueError(f'{loc} 需要一行 1 至 80 字的文字')
                absent = missing_glyphs(msg)
                if absent:
                    raise ValueError(f'{loc} 随包字体缺字 {absent!r}，请改用常用字或绘制符号')
                if any(item.get(field) == 'none' for field in ('fill', 'color')):
                    raise ValueError(f'{loc} 文字与标签底色不可为 none')
            elif op in ('arc', 'sector') and not 0 < item['end'] - item['start'] <= 360:
                raise ValueError(f'{loc} end 须大于 start，差值至多 360 度')

    visit(scene.get('draw'), 'draw', 1, 1)


def _arc(center, rx, ry, a, b, steps):
    for k in range(steps+1):
        angle = math.radians(a+(b-a)*k/steps)
        yield center + complex(rx*math.cos(angle), ry*math.sin(angle))


def _path(node):
    op = node['op']
    if 'points' in node:
        points = [complex(*pt) for pt in node['points']]
        if op == 'curve':
            a, b, c, d = points
            return [(1-t)**3*a + 3*t*(1-t)**2*b + 3*t*t*(1-t)*c + t**3*d
                    for t in (i/64 for i in range(65))]
        return points
    if op in ('sector', 'arc'):
        r = node['r']
        span = node['end']-node['start']
        edge = list(_arc(0j, r, r, node['start'], node['end'], max(3, int(span/2))))
        return [0j]+edge if op == 'sector' and span < 360 else edge
    a, b = node['w']/2, node['h']/2
    if op == 'ellipse':
        return list(_arc(0j, a, b, 0, 360, 150))
    r = min(a, b, node.get('round', 0))
    corners = []
    for k, (x, y) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
        center = complex(x*(a-r), y*(b-r))
        corners.extend(_arc(center, r, r, 90*k, 90*(k+1), 14) if r else [center])
    return corners


def _xy(z):
    return round(z.real), round(z.imag)


def _arrow(d, pts, color, width):
    tip = pts[-1]
    tail = next((z for z in reversed(pts[:-1]) if abs(z-tip)>1), None)
    if tail is None:
        return
    delta = tip - tail
    unit = delta / abs(delta)
    size = min(max(24, width*3.3), abs(delta)*.75)
    base = tip - size*unit
    side = 1j*unit*size*.5
    d.polygon([_xy(tip),_xy(base+side),_xy(base-side)], fill=color)


def _letter(d, node, center, scale):
    x, y = _xy(center)
    msg = node['text']
    size = min(260, max(9, round(node.get('size', 62)*scale)))
    limit = min(1850, round(node.get('maxw', 1500)*scale))
    font = art.font(art.fit(msg, size, limit))
    bounds = font.getbbox(msg, anchor='mm')
    tag = node['op'] == 'tag'
    color = _color(node.get('color', 'ink' if tag else node.get('fill', 'cream')))
    stroke = _color(node.get('stroke', 'none'))
    width = min(24, max(1, round(node.get('width', 3)*scale))) if stroke else 0
    if tag:
        halfw = (bounds[2]-bounds[0])/2 + font.size*.65
        halfh = max(font.size*.76,(bounds[3]-bounds[1])/2+font.size*.25)
        d.rounded_rectangle((x-halfw,y-halfh,x+halfw,y+halfh),halfh,
                            _color(node.get('fill', 'gold')), stroke, width)
    pos = (x-(bounds[0]+bounds[2])/2, y-(bounds[1]+bounds[3])/2)
    d.text(pos,msg,font=font,anchor='mm',fill=color,
           stroke_width=0 if tag else width,stroke_fill=stroke)


def _paint(d, nodes, p, origin=0j, direction=1+0j, reflected=False, *, poses=None):
    # A complex coefficient encodes rotation and uniform scale. Horizontal
    # reflection is -conjugation in the child's local coordinates.
    for node in nodes:
        if not motion.visible(node, p):
            continue
        x, y, scale, turn = motion.pose(node, p)
        pos = complex(x, y)
        center = origin + direction * (-pos.conjugate() if reflected else pos)
        angle = math.radians(turn)
        factor = direction * cmath.rect(scale, -angle if reflected else angle)
        flip = reflected ^ node.get('flip', False)
        if poses and id(node) in poses:
            center, factor, flip = poses[id(node)]
        z = abs(factor)
        op = node['op']
        if op == 'group':
            _paint(d, node['children'], p, center, factor, flip, poses=poses)
            continue
        if op in ('text', 'tag'):
            _letter(d, node, center, z)
            continue
        line = op in ('line', 'arrow', 'curve', 'arc')
        fill = _color(node.get('fill', 'mint'))
        edge = _color(node.get('stroke', node.get('fill', 'gold') if line else 'none'))
        width = min(96, max(1, round(node.get('width', 8 if line else 4)*z)))
        if op == 'circle':
            x, y = _xy(center)
            r = round(node['r']*z)
            if fill or edge:
                d.ellipse((x-r,y-r,x+r,y+r),fill,edge,width)
            continue
        pts = [center+factor*(-q.conjugate() if flip else q) for q in _path(node)]
        if node.get('motion', {}).get('type') == 'trace':
            pts = motion.trace(pts, motion.progress(node, p))
            if not pts:
                continue
        coords = [_xy(q) for q in pts]
        if not line and fill:
            d.polygon(coords,fill)
        if edge:
            if not line:
                coords.append(coords[0])
            d.line(coords,fill=edge,width=width,joint='curve')
            if op == 'arrow':
                _arrow(d,pts,edge,width)


def render(scene, t, p, *, poses=None):
    """Render one frame before the title bug and captions. t in seconds; p in [0,1]."""
    validate(scene)
    image = (Image.new('RGB',(art.W, art.H),_color(scene['bg'])) if 'bg' in scene
             else art.skyframe(t,scene.get('palette',0)))
    _paint(ImageDraw.Draw(image), scene['draw'], p, poses=poses)
    return image
