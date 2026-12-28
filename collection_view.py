"""Render local library thumbnails with the same vector painter as the film."""
from __future__ import annotations

from base64 import b64encode
from contextlib import contextmanager
from functools import lru_cache
import hashlib
from html import escape
from io import BytesIO
import json
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw, ImageStat, features

import art
import diagram


TILE = (400, 236)


@contextmanager
def _output(path):
    """Never partially update an existing gallery if rendering fails."""
    if any(p.is_symlink() or getattr(p,'is_junction',lambda: False)() for p in (path,path.parent)):
        raise ValueError('预览不能写入符号链接')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        yield tmp
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _nodes(items):
    for item in items:
        yield item
        if item['op'] == 'group':
            yield from _nodes(item['children'])


class _Box:
    """Measure the same shapes the renderer sends to PIL, including rotations."""
    def __init__(self):
        self.x0 = self.y0 = float('inf')
        self.x1 = self.y1 = -float('inf')

    def line(self, pts, fill=None, width=1, **kwargs):
        x, y = zip(*pts)
        pad = width / 2
        self.x0 = min(self.x0, min(x)-pad)
        self.x1 = max(self.x1, max(x)+pad)
        self.y0 = min(self.y0, min(y)-pad)
        self.y1 = max(self.y1, max(y)+pad)

    def polygon(self, pts, fill=None):
        self.line(pts, width=0)

    def ellipse(self, rect, *args):
        self.line([rect[:2], rect[2:]], width=0)


def _times(nodes):
    moving = {'dx', 'dy', 'grow', 'spin', 'at', 'off'}
    if not any(moving.intersection(n) for n in _nodes(nodes)):
        return [.75]
    samples = {i/10 for i in range(11)}

    def visit(items, a, b):
        # A child may appear only during a short overlap with its parent.
        for node in items:
            start = max(a, node.get('at', 0))
            stop = min(b, node.get('off', 1))
            if stop <= start:
                continue
            if node['op'] == 'group':
                visit(node['children'], start, stop)
            elif len(samples) < 20 and not any(start <= t < stop for t in samples):
                samples.add((start+stop)/2)
    visit(nodes, 0, 1)
    return sorted(samples)


def _encode(images, times):
    buffer = BytesIO()
    options = {}
    if len(images) > 1:
        options.update(save_all=True, append_images=images[1:], loop=0,
                       duration=[max(45, round((b-a)*1750)) for a,b in zip(times,times[1:])] + [550])
    if features.check('webp'):
        images[0].save(buffer, 'WEBP', lossless=True, method=1, **options)
        mime = 'image/webp'
    else:
        fmt = 'GIF' if options else 'PNG'
        images[0].save(buffer, fmt, **options)
        mime = 'image/' + fmt.lower()
    return mime, buffer.getvalue()


@lru_cache(maxsize=64)
def _preview(serialized):
    nodes = json.loads(serialized)
    diagram.validate({'draw':[dict(op='group', children=nodes)]})
    if any(n['op'] in ('tag', 'text') for n in _nodes(nodes)):
        raise ValueError('收藏预览仅支持无文字图形')
    times = _times(nodes)
    box = _Box()
    for t in times:
        diagram._paint(box, nodes, t)
    if box.x0 > box.x1:
        raise ValueError('组件没有可见图形')
    w = max(1,round(box.x1-box.x0))
    h = max(1,round(box.y1-box.y0))
    # Keep one camera for all motion samples, or a moving object would stand still.
    ratio = min((TILE[0]-48)/w, (TILE[1]-38)/h, 5)
    center = complex(box.x0+box.x1,box.y0+box.y1)/2
    origin = complex(*TILE)-center*(ratio*2)
    frames, areas = [], []
    for t in times:
        frame = Image.new('RGBA',tuple(2*v for v in TILE))
        diagram._paint(ImageDraw.Draw(frame), nodes, t, origin, complex(2*ratio))
        frame = frame.resize(TILE, Image.Resampling.LANCZOS)
        frames.append(frame)
        areas.append(sum(frame.getchannel('A').histogram()[128:]))
    hero = max(range(len(times)),key=lambda i:(areas[i],-abs(times[i]-.75)))
    mask = frames[hero].getchannel('A')
    mean = ImageStat.Stat(frames[hero].convert('L'), mask).mean[0] if mask.getbbox() else 255
    # Give light and dark objects contrasting surrounds, including transparent holes.
    color = '#1B344B' if mean > 133 else '#E4F0EA'
    pictures = []
    for frame in frames:
        tile = Image.new('RGB', TILE, color)
        tile.paste(frame,mask=frame.getchannel('A'))
        pictures.append(tile)
    still = _encode([pictures[hero]], [])
    dynamic = any(item != pictures[0] for item in pictures[1:])
    anim = _encode(pictures, times) if dynamic else None
    return still, anim, w, h


def _asset(record):
    return _preview(json.dumps(record['nodes'], sort_keys=True, separators=(',', ':')))


def _uri(encoded):
    mime, data = encoded
    return f'data:{mime};base64,'+b64encode(data).decode('ascii')


def sheet(rows, path):
    """Write a one-page contact sheet of (record, action, shot numbers)."""
    rows = list(rows)
    if len(rows)>12:
        raise ValueError('每页组件对照图最多容纳 12 项')
    path = Path(path)
    cols = 3 if len(rows) in (3,5,6,9) else 4 if len(rows)>6 else 2
    gap, step_x, step_y = 24, 424, 410
    width = gap + step_x*cols
    height = 171 + step_y*max(1,(len(rows)+cols-1)//cols)
    paper = Image.new('RGB',(width,height),'#F6F5ED')
    d = ImageDraw.Draw(paper)
    def text(x,y,content,size,limit,color=art.INK,anchor='lm'):
        art.say(d,(x,y),content,size,color,limit,anchor)
    text(32,56,'本期组件对照',57,430)
    text(width-32,57,f'{len(rows):02}  件插画',30,280,'#126D60','rm')
    text(34,116,'按图形指纹核对同一件插画，镜号从 1 开始。',26,width-75,'#526676')
    if not rows:
        text(width//2,330,'本期没有入库或复用的插画',42,width-100,anchor='mm')
    mask = Image.new('L',TILE)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,TILE[0]-1,TILE[1]-1),22,fill=255)
    for i,(record,action,shots) in enumerate(rows):
        x,y = gap + (i%cols)*step_x, 158 + (i//cols)*step_y
        d.rounded_rectangle((x,y,x+399,y+382),22,fill='#FFFFFF',outline='#DAE3E0',width=2)
        still = _asset(record)[0]
        with Image.open(BytesIO(still[1])) as tile:
            paper.paste(tile.convert('RGB'),(x,y),mask)
        text(x+18,y+271,record['name'],34,245)
        badge = '#ACE8D2' if '复用' in action else '#FFE2AB' if action.startswith('新') else '#DCE5F3'
        d.rounded_rectangle((x+272,y+250,x+383,y+293),15,fill=badge)
        text(x+327,y+272,action,24,101,anchor='mm')
        text(x+19,y+321,'镜号   '+str(shots),24,362,'#334E68')
        text(x+19,y+355,'图形指纹   '+record['id'][:12],23,362,'#516675')
    with _output(path) as tmp:
        paper.save(tmp,'JPEG',quality=94,subsampling=0)
    return path


def _card(record):
    still, anim, width, height = _asset(record)
    name = escape(record['name'])
    code, origin = escape(record['id']), escape(record['origin'])
    tags = ' · '.join(escape(t) for t in record['tags'])
    if anim:
        play = f'<button class="motion" data-anim="{_uri(anim)}" aria-pressed="false">播放动作</button>'
    else:
        play = '<span class="static">静态插画</span>'
    return f"""<article>
<div class="tile"><img width="400" height="236" loading="lazy" src="{_uri(still)}" alt="{name}"></div>
<div class="body">
<div class="row"><h2>{name}</h2>{play}</div>
<p class="tags">{tags or '仅按名称匹配'}</p>
<p class="size">画面约 {width} × {height} 像素</p>
<div class="row"><details><summary>图形 <code>{code[:10]}</code></summary>
<p>图形指纹<code>{code}</code></p>
<p>最初成片指纹<code>{origin}</code></p></details>
<button class="copy">复制给助手</button></div>
</div></article>"""


_SCRIPT = """
const list = [...document.querySelectorAll('article')];
const search = document.querySelector('input');
const status = document.querySelector('#status');
const manual = document.querySelector('textarea');
function resetMotion(b) {
    b.closest('article').querySelector('img').src=b.dataset.poster;
    b.setAttribute('aria-pressed', 'false');
    b.textContent='播放动作';
}
for (const b of document.querySelectorAll('.motion')) {
    const img=b.closest('article').querySelector('img');
    b.dataset.poster=img.src;
    b.onclick=()=>{
        const play=b.getAttribute('aria-pressed')==='false';
        for(const active of document.querySelectorAll('.motion[aria-pressed="true"]')) resetMotion(active);
        if(play){
            img.src=b.dataset.anim;
            b.setAttribute('aria-pressed','true');
            b.textContent='停止播放';
        }
    };
}
function filter(){
    const term=search.value.trim().toLowerCase();
    let total=0;
    for(const card of list){
        const words=['h2','.tags','details'].map(k=>card.querySelector(k).textContent).join(' ').toLowerCase();
        card.hidden=!words.includes(term);
        if(!card.hidden)total++;
        const active=card.querySelector('.motion[aria-pressed="true"]');
        if(card.hidden && active)resetMotion(active);
    }
    document.querySelector('#count').textContent=total+' / '+list.length+' 件';
    document.querySelector('#empty').hidden=total>0;
}
search.oninput=filter;
filter();
for(const b of document.querySelectorAll('.copy')){
    b.onclick=async()=>{
        const name=b.closest('article').querySelector('h2').textContent;
        const text='请先在本机组件库里查找「'+name+'」，如果适合本期画面，就复用这件插画。';
        manual.hidden=true;
        try {
            await navigator.clipboard.writeText(text);
            status.textContent='已复制。把这句话粘贴给助手即可。';
        } catch {
            status.textContent='浏览器未允许自动复制。请手动复制选中的文字。';
            manual.hidden=false;
            manual.value=text;
            manual.focus();
            manual.select();
        }
        document.querySelector('#notice').hidden=false;
    };
}
document.querySelector('#close').onclick=()=>document.querySelector('#notice').hidden=true;
"""

_STYLE = """
*{box-sizing:border-box}
body{background:#f6f5ed;color:#142e42;margin:0;font:16px/1.65 system-ui,'PingFang SC','Microsoft YaHei',sans-serif}
main,header,footer{width:min(1390px,92%);margin:auto}
header,.row,.tools{display:flex;align-items:center;justify-content:space-between;gap:9px}
header,footer{padding:20px 0;color:#4e6477;font-size:14px}
header{border-bottom:1px solid #d5ddd4}
.brand{color:#142e42;font-weight:750;font-size:18px;display:flex;align-items:center;gap:11px}
svg{width:34px;height:34px}
h1,h2,p{margin:0}
h1{font-size:clamp(34px,4vw,56px);line-height:1.22;letter-spacing:-.03em;margin:33px 0 12px}
.intro{max-width:780px;color:#455e70}
.tools{margin:26px 0 20px;gap:14px}
input,button,textarea{font:inherit;color:inherit}
input{border:1px solid #c2d1cc;border-radius:13px;padding:12px 16px;width:min(530px,77%);min-width:0;background:#fffefa}
#count{font-size:14px;color:#0d695e;font-weight:680;white-space:nowrap}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,310px),1fr));gap:18px}
article{border:1px solid #dbe0d6;border-radius:20px;background:#fffefa;min-width:0;overflow:hidden}
.tile{aspect-ratio:400/236;background:#e4f0ea}
img{width:100%;height:100%;display:block}
.body{padding:16px 18px 18px}
h2{font-size:21px;line-height:1.45;overflow-wrap:anywhere}
.static,.tags,.size,details{font-size:14px;color:#506779}
.tags{margin:6px 0 0;overflow-wrap:anywhere}
.size{margin:5px 0 15px;padding-bottom:14px;border-bottom:1px solid #e0e6de}
button,summary{cursor:pointer}
button,.static{flex-shrink:0;white-space:nowrap}
button{font-size:14px;border:none;padding:8px 12px;border-radius:10px;background:#d7f1e3;color:#075b52;font-weight:670}
button:hover,.motion[aria-pressed=true]{background:#bce9d2}
button:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid #b75c0a;outline-offset:2px}
.copy{background:#142e42;color:white}
.copy:hover{background:#087160}
details{min-width:0;overflow-wrap:anywhere}
details[open] p{margin-top:10px}
details p code{display:block;font-size:12px;user-select:all}
summary code{font-size:13px}
#empty{margin:60px 0;text-align:center}
#notice{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);width:min(540px,92%);padding:14px 18px;border-radius:18px;background:#142e42;color:white;box-shadow:0 8px 26px #1020352b}
textarea{width:100%;color:#142e42;border:0;border-radius:7px;margin-top:9px}
footer{border-top:1px solid #d5ddd4;margin-top:35px}
@media(max-width:430px){.body{padding:14px 13px}.row{gap:5px}.tools{gap:7px}input{padding:12px 9px}.brand{font-size:16px}header{font-size:12px}}
"""


def gallery(records, path):
    """Build the offline page from verified records, never from an old HTML file."""
    path = Path(path)
    script_hash = b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    with _output(path) as tmp:
        with tmp.open('w',encoding='utf-8',newline='\n') as f:
            f.write(f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'">
<title>我的组件库 · 友聊剪辑</title><style>{_STYLE}</style></head>
<body><header><div class="brand"><svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#142e42"/><path fill="#95eccb" d="M11 10 L24 20 L11 30Z"/><path stroke="#ffce77" stroke-linecap="round" stroke-width="4" d="M28 12v16"/></svg>友聊剪辑</div>保存在这台电脑上</header>
<main><h1>我的组件库</h1>
<p class="intro">这里是做视频时留下的原创插画。下次说选题时，助手会查找合适的对象。想点名某件插画，也可以复制一句话给助手。</p>
<div class="tools"><input type="search" aria-label="搜索我的组件库" placeholder="搜名称、别名或指纹"><span id="count" role="status"></span></div>
<div id="cards">""")
            for record in records:
                f.write(_card(record))
            f.write(f"""</div><p id="empty" hidden>没有找到匹配的插画。试试别的叫法，或让助手为新题目画一件。</p>
<div id="notice" hidden><div class="row"><span id="status" role="status"></span><button id="close">关闭</button></div><textarea rows="3" readonly hidden aria-label="给助手的提示"></textarea></div>
</main><footer>展开图形指纹，可以与工程里的记录核对。尺寸按预览取样估算，实际大小取决于镜头中的缩放。动作按统一速度预览。</footer>
<script>{_SCRIPT}</script></body></html>
""")
    return path
