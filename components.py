"""Original motion illustrations. Parameters in, ordinary DRAW.md nodes out.

No asset loading, user code, networking, font measurements or random layout.
Picture slots keep the same time base as the containing scene.
"""
from __future__ import annotations

from math import cos, sin, radians


def _entry(name, cues, required, optional, **example):
    return dict(name=name, cues=cues.split(), required=['heading', *required.split()],
                optional=optional.split(), example=example)


# These examples are for preview only. Never inject example copy into a film.
CATALOG = {
    'question': _entry('月下提问', '问题 为什么 怎么 真的 能不能 吗 问号 好奇 悬念 开场 疑问 ？', '', 'sub picture',
                       heading='月亮为什么跟着我？', sub='换个位置再看一眼'),
    'compare': _entry('并排看差别', '并排 差别 区别 不同 左右 比较 对比 一边 还是 相反 同样 前后 两种 反过来',
                      'pair', 'notes left right', heading='同一片天空，两种飞法',
                      pair=['顺着风', '迎着风'], notes=['借力飞行', '顶住气流']),
    'ratio': _entry('占比圆环', '占比 百分之 % 比例 调查 受访者 份额 占了 多数 少数 圆环', 'percent', 'sub source',
                    heading='走过了多少路？', percent=62.5, sub='全程八段，已走完五段', source='等长路段示意'),
    'quote': _entry('原话摘录', '引语 说过 写道 原话 原文 摘录 引用 留言 援引 寄语 信纸',
                    'source', 'sub', heading='风停之前，再放一次风筝。', source='小禾的日记（虚构）', sub='春游那天'),
    'study': _entry('研究手记', '研究 实验 报告 证据 资料 记录 论文 样本 发现 观察 访谈 调查 结论 文献 笔记',
                    'sub source', 'picture', heading='哪一盆先发芽？', sub='每天观察同一批种子', source='课堂观察记录示例'),
    'steps': _entry('星图路线', '步骤 流程 依次 路线 阶段 先 再 然后 接着 最后 出发 经过 到达 顺序',
                    'items', 'sub', heading='沿着河岸散步', items=['出门', '过桥', '绕过小岛', '回到家'], sub='跟着河边的灯走'),
    'zoom': _entry('放大观察', '放大 镜头 观察 特写 细节 内部 仔细 看清 注意 看看 拆开 放大镜',
                   'picture', 'sub', heading='叶片里的小路', sub='从主脉分向两侧', picture=[
                       {'op':'ellipse', 'w':330, 'h':190, 'turn':-18, 'fill':'mint'},
                       {'op':'line', 'points':[[-182,59],[127,-42]], 'stroke':'ink', 'width':11},
                       *[{'op':'line', 'points':[[x-40,y-68],[x,y],[x+72,y+34]], 'stroke':'ink', 'width':8}
                         for x,y in [(-65,21),(0,0),(65,-21)]]]),
    'dialogue': _entry('一问一答', '问道 回答 问我 对话 聊天 消息 回复 回我 说 发来 留言 气泡 文字 交流',
                       'pair', 'notes', heading='约一次出发', pair=['明天去看日出吗？', '好，老地方见。'], notes=['小星', '阿云']),
    'cause': _entry('变化轨迹', '导致 带来 于是 变成 变化 因为 所以 原因 影响 结果 使得 形成 变为 最终 推动',
                    'pair', 'sub', heading='一场雨的变化', pair=['气温下降', '水汽凝结'], sub='空气冷却到露点时'),
    'ending': _entry('纸飞机收尾', '收尾 回扣 答案 试试 下次 不妨 你呢 建议 记住 可以 结尾 不如 一起 告别',
                     '', 'sub picture', heading='把想法折成纸飞机', sub='下一次，换你来试试'),
}

DARK, BLUE, SHADE = '#10213B', '#254364', '#3A6183'
LIGHT, TEAL = '#FFEBC0', '#166361'


def _text(x, y, text, size, maxw, fill='cream', **kw):
    return dict(op='text', x=x, y=y, text=text, size=size, maxw=maxw, fill=fill, **kw)


def _disc(x, y, r, fill, **kw):
    return dict(op='circle', x=x, y=y, r=r, fill=fill, **kw)


def _box(x, y, w, h, fill, radius=0, **kw):
    return dict(op='rect', x=x, y=y, w=w, h=h, fill=fill, round=radius, **kw)


def _line(points, color, width, op='line', **kw):
    return dict(op=op, points=points, stroke=color, width=width, **kw)


def _poly(points, color, **kw):
    return dict(op='poly', points=points, fill=color, **kw)


def _group(x, y, children, **kw):
    return dict(op='group', x=x, y=y, children=children, **kw)


def _star(x, y, r, color='gold', **kw):
    pts = [[0,-r], [r*.22,-r*.22], [r*.8,0], [r*.22,r*.22],
           [0,r], [-r*.22,r*.22], [-r*.8,0], [-r*.22,-r*.22]]
    return _poly(pts, color, x=x, y=y, **kw)


def _rise(at=0, dist=28):
    return dict(at=at, until=at+.2, dy=-dist)


def _float(x, y, children, at=0, scale=1.0):
    return _group(x, y+26, children, scale=scale*.92, grow=1/.92, **_rise(at, 26))


def _title(text):
    return _text(960, 196, text, 87, 1610, stroke='ink', width=3)


def _linebreak(s):
    if len(s) <= 9:
        return [s]
    mid = (len(s)+1)//2
    # Keep a percentage or decimal intact for the evidence checker and viewer.
    if any(c.isdigit() for c in s) or '百分之' in s:
        return [s]
    choices = [i for i in range(mid-2, mid+3) if s[i] not in '。！？、，,：％%”）']
    if not choices:
        return [s]
    k = min(choices, key=lambda i: (s[i-1] not in '。！？、，, ·', abs(i-mid)))
    return [s[:k].rstrip(), s[k:].lstrip()]


def _headline(p, x, y, w, main='cream', accent='gold', size=110):
    rows = _linebreak(p['heading'])
    return [_text(x, y+(i-(len(rows)-1)/2)*(size+18)+24, s, size, w,
                  accent if i else main, **_rise(.08*i,24)) for i,s in enumerate(rows)]


def _ornament(x, y, w, color, at=.17):
    return _group(x,y,[_line([[-w/2,0],[-28,0]],color,4),
                       _star(0,0,20,color), _line([[28,0],[w/2,0]],color,4)],
                  scale=.18,grow=1/.18,at=at,until=at+.32)


def _plane():
    return [_poly([[-164,-62],[172,-104],[-52,46]], 'cream'),
            _poly([[-52,46],[-56,121],[172,-104]], '#73AEC7'),
            _poly([[-56,121],[-3,58],[172,-104]], '#427EA1'),
            _poly([[-26,30],[172,-104],[61,129]], 'mint'),
            _line([[-121,-43],[-79,-9]],'gold',9)]


def _question(p):
    mark = [_line([[-94,-57],[-86,-202],[101,-191],[96,-65]], DARK, 46, 'curve'),
            _line([[96,-65],[96,15],[0,-6],[0,82]], DARK, 46, 'curve'),
            _star(0,146,44,'coral',spin=85)]
    hero = p.get('picture', mark)
    nodes = [_disc(1390,463,310,BLUE), _disc(1390,463,290,SHADE),
             _disc(1390,463,264,'gold'), _disc(1379,447,245,LIGHT),
             _group(1390,463,[_star(285,16,44), _star(-268,99,32,'mint'),
                              _star(-1,-288,17,'white')],turn=-29,spin=47),
             _star(1740,298,17,'mint',dy=30), _star(1153,210,14,dy=-16),
             _float(1390,465,hero),
             *_headline(p, 588, 420 if 'sub' in p else 460, 911),
             _ornament(585,594 if 'sub' in p else 644,706,'gold')]
    if 'sub' in p:
        nodes.append(_text(585,712,p['sub'],58,913,'mint',**_rise(.32)))
    return nodes


def _compare(p):
    nodes = [_title(p['heading'])]
    for i,key in enumerate(('left','right')):
        x = 553+i*814
        at = .23*i
        tone, bg = [('gold','#443655'),('mint','#114450')][i]
        hero = p.get(key, [_group(0, 0, _plane(), turn=9-i*21, flip=bool(i), dy=-20)])
        stage = [_box(0,15,740,500,'out',94),_box(0,0,740,500,bg,94,stroke=tone,width=5),
                 _star(-271,-129,24,tone,spin=37), _star(241,-30,12,'cream',spin=41),
                 _star(268,-148,30,'cream',dy=-20), _star(-236,-61,10,tone),
                 _group(0,-94,hero,scale=.88),
                 _text(0,100,p['pair'][i],78,663,tone)]
        if 'notes' in p:
            stage.append(_text(0,207,p['notes'][i],48,650,'cream',**_rise(at+.23,22)))
        nodes.append(_float(x,535,stage,at))
    return nodes


def _ratio(p):
    v = p['percent']
    ring = [_disc(0,0,283,DARK),_disc(0,0,242,BLUE),
            _disc(0,0,184,DARK)]
    # The circular encoding and label are never tweened independently.
    if v:
        ring.append(dict(op='arc',x=0,y=0,r=213,start=-90,end=-90+3.6*v,
                         stroke='mint',width=58))
    for i in range(40):
        a = radians(9*i)
        end = 274 if i%10==0 else 265
        ring.append(_line([[253*cos(a),253*sin(a)],[end*cos(a),end*sin(a)]],
                          'gold' if i%10==0 else SHADE, 5))
    label = str(v).removesuffix('.0') + '%'
    ring.append(_text(0,0,label,132,327,'gold'))
    y = 390 if 'sub' in p else 453
    nodes = [_float(492,467,ring),
             _group(492,467,[_star(310,0,23),_star(-310,0,30,'mint')],turn=-51,spin=39),
             *_headline(p,1257,y,913, size=97),
             _ornament(1257,y+153,674,'mint')]
    if 'sub' in p:
        nodes.append(_text(1257,654,p['sub'],58,932,'mint',**_rise(.22)))
    if 'source' in p:
        nodes.append(_text(1257,761,p['source'],44,1010,'pale',stroke=DARK,width=3,**_rise(.36)))
    return nodes


def _quote(p):
    marks = [_disc(0,0,34,'coral'),
             _line([[-21,-7],[-34,-67],[28,-69],[31,-104]],'coral',27,'curve')]
    nodes = [_box(960,497,1440,553,'out',20,turn=-3),
             _box(960,468,1440,553,'gold',20,turn=3),
             _box(960,471,1440,553,'cream',20),
             _poly([[1546,748],[1680,614],[1680,748]],DARK),
             _poly([[1546,748],[1680,614],[1546,614]],'#E79E66')]
    for j in range(2):
        nodes.append(_group(280+j*94,288,marks,turn=12,dy=18,spin=-12))
        nodes.append(_group(1630-j*94,518,marks,turn=187,dy=-18,spin=-7))
    nodes.extend([_text(960,444,p['heading'],103,1170,DARK,**_rise(0)),
                  _ornament(960,521,890,'coral')])
    if 'sub' in p:
        nodes.append(_text(960,615,p['sub'],49,1100,TEAL,**_rise(.15)))
    nodes.append(_text(960,705 if 'sub' in p else 660,p['source'],49,1120,DARK,**_rise(.3)))
    return nodes

def _microscope():
    return [_line([[-65,-73],[96,-166],[151,121],[-21,99]], DARK,31,'curve'),
            _box(-30,47,154,16,DARK,7),
            _box(-64,40,88,11,'gold',5),
            _group(-76,-61,[_box(0,0,40,141,DARK,5),_box(0,-8,66,103,'coral',11,stroke=DARK,width=5),
                            _box(0,-79,75,15,DARK,6)],turn=24,spin=-4),
            _disc(51,-42,34,DARK),_disc(51,-42,19,'gold'),
            _box(0,111,258,39,DARK,18),_star(-102,19,14,'coral',spin=63)]


def _study(p):
    board = [_box(0,16,600,524,'out',50),_box(0,0,600,524,'#CF835F',50),
             _box(0,0,544,476,'cream',27), _box(0,0,502,425,'mint',22),
             _box(0,-240,264,93,DARK,29),_box(0,-251,211,16,SHADE,8),
             _disc(0,-278,42,DARK), _disc(0,-281,19,'gold'),
             _group(0,0,p.get('picture', _microscope()),scale=1.1)]
    return [_float(503,491,board),
            *_headline(p,1266,370,888,size=96),
            _line([[0,0],[791,-3]],'coral',12,x=872,y=520,scale=.15,grow=1/.15,at=.15,until=.51),
            _text(1266,630,p['sub'],62,958,'mint',**_rise(.26)),
            _text(1266,761,p['source'],45,1024,'pale',stroke=DARK,width=3,**_rise(.38))]


def _steps(p):
    steps = p['items']
    length = len(steps)
    spacing = min(700,1640/length)
    points = [[960+(i-(length-1)/2)*spacing,454-29*i]
              for i in range(length)]
    nodes = [_title(p['heading']),_line(points, DARK,19), _line(points,SHADE,7)]
    badges = []
    for i, (x,y) in enumerate(points):
        at = i*.51/(length-1)
        tone = ['gold','mint','coral','cream'][i]
        if i:
            a,b = points[i-1]
            nodes.append(_line([[0,0],[x-a,y-b]],tone,8,x=a,y=b,
                               at=at*.87-.08,until=at+.05,scale=.13,grow=1/.13))
        badges.extend([_float(x,y,[_disc(0,0,73,DARK,stroke=tone,width=6),
                                  _disc(0,0,55,tone),
                                  _text(0,0,str(i+1),73,90,DARK)],at),
                      _star(x-80,y-54,21,tone,at=at,spin=92),
                      _text(x,y+163,steps[i],65,spacing-38,'cream',**_rise(at+.03,24))])
    nodes.extend(badges)
    nodes.append(_star(points[-1][0]+95,points[-1][1]+36,28,'gold',spin=80))
    if 'sub' in p:
        nodes.append(_text(960,764,p['sub'],56,1470,'mint',stroke=DARK,width=3,**_rise(.57)))
    return nodes


def _zoom(p):
    lens = [_line([[-191,190],[-318,318]],DARK,61),
            _line([[-222,221],[-339,338]],'coral',73),
            _line([[-234,216],[-328,310]],LIGHT,11),
            _disc(0,0,295,DARK),_disc(0,0,283,'mint'),
            _disc(0,0,265,BLUE),_disc(0,0,248,DARK),
            _group(0,0,p['picture'],scale=.72,grow=1.38,at=.1,until=.5),
            dict(op='arc',x=0,y=0,r=252,start=208,end=249,stroke='cream',width=12,spin=24)]
    nodes = [_group(535,475,lens,dx=24,dy=-25,until=.47),
             _star(263,245,43,'gold',spin=76),
             _star(823,678,29,'mint',spin=-40),
             _star(210,318,15,'cream',spin=51),
             *_headline(p,1319,395 if 'sub' in p else 464,866,size=95)]
    if 'sub' in p:
        nodes.extend([_line([[0,0],[772,0]],'mint',7,x=928,y=564,
                            at=.16,until=.47,scale=.13,grow=1/.13,op='arrow'),
                      _text(1319,712,p['sub'],59,873,'gold',**_rise(.35))])
    return nodes


def _dialogue(p):
    nodes = [_title(p['heading'])]
    for i,x in enumerate([282,1638]):
        at = i*.35
        y = 398+i*279
        tone = ['gold','mint'][i]
        face = [_disc(0,0,99,tone,stroke=DARK,width=9),
                _disc(-28,-13,10,DARK), _disc(28,-13,10,DARK),
                _line([[-23,12],[-19,42],[19,42],[23,12]],DARK,7,'curve'),
                _disc(-54,14,10,'coral'), _disc(54,14,10,'coral'),
                _star(69,-75,30,'white',spin=-82)]
        nodes.append(_float(x,y,face,at))
        if 'notes' in p:
            nodes.append(_text(x,y+138,p['notes'][i],44,311,tone,stroke=DARK,width=3,**_rise(at,11)))
        bubble = [_box(0,13,982,198,DARK,95), _box(0,0,982,198,tone,95),
                  _poly([[-437,-43],[-551,51],[-410,44]],tone,flip=bool(i)),
                  _text(0,0,p['pair'][i],74,882,DARK)]
        nodes.append(_float(960+(i*2-1)*20,y,bubble,at+.07))
    # Three typing dots give way to the answer on the exact same frame.
    for j in range(3):
        nodes.append(_disc(932+j*46,677,13,'mint',at=.17+j*.06,off=.42,dy=-14,until=.40))
    return nodes


def _cause(p):
    nodes = [_title(p['heading'])]
    for i,x in enumerate([495,1425]):
        tone = ['gold','mint'][i]
        orb = [_disc(0,0,197,DARK,stroke=tone,width=5),
               _disc(0,0,178,BLUE if not i else TEAL),
               _box(0,0,667,138,tone,69),
               _text(0,0,p['pair'][i],76,597,DARK),
               _group(0,0,[_star(0,-193,29,tone),_star(0,193,34,tone)],turn=-39,spin=78)]
        nodes.append(_float(x,488,orb,.32*i))
    nodes.extend([_line([[0,0],[216,0]],'cream',24,x=848,y=488,
                        scale=.15,grow=1/.15,at=.12,until=.49,op='arrow'),
                  _star(913,410,23,spin=49,dx=57),
                  _star(998,558,16,'mint',spin=67,dx=33)])
    if 'sub' in p:
        nodes.append(_text(960,788,p['sub'],60,1560,'cream',stroke=DARK,width=3,**_rise(.4,17)))
    return nodes


def _ending(p):
    nodes = [_disc(959,356,222,BLUE),_disc(959,356,189,DARK),
             _line([[70,501],[330,242],[624,638],[817,446]],SHADE,5,'curve'),
             _line([[1778,331],[1483,171],[1350,404],[1171,393]],SHADE,5,'curve'),
             _group(960,365,p.get('picture',_plane()),scale=.82,grow=1/.82,
                    dy=-17,until=.59),
             _star(587,282,51,'gold',spin=70), _star(326,499,23,'mint',dy=-31),
             _star(1293,261,27,'mint',spin=-56), _star(1451,468,47,'gold',dy=-24),
             _star(407,306,12,'cream',spin=52),_star(1632,416,13,'cream',dy=24),
             _text(960,668,p['heading'],108,1608,'cream',stroke='ink',width=4,**_rise(.05))]
    if 'sub' in p:
        nodes.append(_text(960,796,p['sub'],63,1522,'gold',stroke=DARK,width=3,**_rise(.31,22)))
    return nodes


_BUILDERS = dict(question=_question, compare=_compare, ratio=_ratio, quote=_quote,
                 study=_study, steps=_steps, zoom=_zoom, dialogue=_dialogue,
                 cause=_cause, ending=_ending)


def _short(s, limit, key):
    if not isinstance(s,str) or not s.strip() or not s.isprintable() or len(s)>limit:
        raise ValueError(f'组件 {key} 需为 1 至 {limit} 字的单行短句')
    return s.strip()


def draw(component, params):
    """Build a new scene. Expand symbols and validate limits with diagram as usual."""
    if not isinstance(component,str) or component not in CATALOG:
        raise ValueError(f'未知视觉组件 {component!r}')
    if not isinstance(params,dict):
        raise ValueError(f'{component} 参数需要 JSON 对象')
    spec = CATALOG[component]
    missing = set(spec['required'])-params.keys()
    extra = params.keys()-set(spec['required']+spec['optional'])
    if missing or extra:
        raise ValueError(f'{component} 参数不正确，缺少 {sorted(missing)}，多出 {sorted(map(str,extra))}')
    p = {}
    for key,v in params.items():
        if key == 'percent':
            if type(v) not in (int,float) or not 0 <= v <= 100 or round(v,3) != v:
                raise ValueError('ratio.percent 填 0 到 100 的数值，最多三位小数')
            p[key] = v or 0
        elif key in ('picture','left','right'):
            if not isinstance(v,list) or not 1 <= len(v) <= 320 or not all(isinstance(e,dict) for e in v):
                raise ValueError(f'{component}.{key} 应填局部画面图形数组，见 DRAW.md')
            p[key] = v
        elif key in ('pair','notes','items'):
            count = 4 if key=='items' else 2
            if not isinstance(v,list) or not 2 <= len(v) <= count:
                raise ValueError(f'{component}.{key} 需要 {"2 到 4" if count==4 else "2"} 条短句')
            limit = {'items':9,'pair':18 if component=='dialogue' else 13,
                     'notes':8 if component=='dialogue' else 15}[key]
            p[key] = [_short(s,limit,key) for s in v]
        else:
            p[key] = _short(v,{'heading':20,'sub':24,'source':28}[key],key)
    return _BUILDERS[component](p)
