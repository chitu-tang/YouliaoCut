"""Rebuild both offline catalog previews with the installed package Python."""
from __future__ import annotations

from base64 import b64encode
from html import escape
from io import BytesIO
import json
from pathlib import Path

from PIL import Image, ImageDraw

import art
import components
import diagram
import visual

ROOT = Path(__file__).resolve().parent
SIZE = (480, 270)
# Group, a natural-language search, and a short direction for the assistant.
GUIDE = {
    'question': ('首尾', '月亮旁边升起问号', '开场先抛出一个问题，让观众带着好奇往下看。'),
    'compare': ('解释', '两边并排比较飞行方向', '把两种情况并排放，让人一眼看清差别。'),
    'ratio': ('资料', '圆环显示走完全程的百分比', '用圆环显示占比，写清总数或范围，核对数字和出处。'),
    'quote': ('资料', '信纸上摘录一句日记', '把一句原话放在纸上，核对原文并注明出处。'),
    'study': ('资料', '翻看种子的观察记录', '把观察到的结果和资料来源放在同一页。'),
    'steps': ('解释', '沿着路线依次经过四站', '按先后顺序标出两到四步，让观众跟着走。'),
    'zoom': ('解释', '放大一片树叶的细节', '画出具体物件，放大一个容易忽略的细节。'),
    'dialogue': ('故事', '聊天时一问一答', '让两句对话先后出现，把情景演给观众看。'),
    'cause': ('故事', '用箭头连接变化前后', '用箭头串起变化的前后两端，讲清其中的联系。'),
    'ending': ('首尾', '纸飞机飞到中央收尾', '结尾回到开头的问题，留下一句能记住的话。'),
}


def uri(image, fmt='WEBP', **options):
    buf = BytesIO()
    image.save(buf, format=fmt, **options)
    return f'data:image/{fmt.lower()};base64,' + b64encode(buf.getvalue()).decode('ascii')


def render(key, params):
    scene = diagram.expand(dict(scenes=[dict(draw=components.draw(key, params))]))['scenes'][0]
    frames = [diagram.render(scene, p * 4, p).resize(SIZE, Image.Resampling.LANCZOS)
              for p in (n/24 for n in range(25))]
    animation = uri(frames[0], save_all=True, append_images=frames[1:], loop=0, method=4,
                    duration=[125]*24 + [1400], quality=83)
    return frames[-1], animation


def overview(posters):
    """One wide editorial heading and one actual frame from each component."""
    w,h = SIZE
    gap,foot = 32,70
    dx,dy = w+gap,h+foot
    rows=(len(posters)+5)//4
    image=Image.new('RGB',(4*dx+gap,rows*dy+gap),'#FAF8F1')
    d=ImageDraw.Draw(image)
    label='#116A5D'
    def line(x,y,text,size,color=art.INK):
        d.text((x,y),text,fill=color,font=art.font(size),anchor='lm')
    line(55,69,'YouliaoCut   /   友聊剪辑',32,label)
    line(50,158,'视觉组件库',102)
    line(55,254,'打开「视觉组件库.html」，看动画、选镜头',35)
    # A small orbit echoes the question and ending motifs.
    center=(839,151)
    d.ellipse((737,49,941,253),fill='#99E6CF')
    d.arc((670,90,1008,212), 0, 360, fill=art.INK, width=4)
    d.ellipse((754,66,924,236),fill='#99E6CF')
    d.text(center,str(len(posters)),font=art.font(115),anchor='mm',fill=art.INK)
    art.gleam(d,980,116,33,'#E98D3B')
    art.gleam(d,692,185,22,label)
    mask=Image.new('L',SIZE)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),18,fill=255)
    for j,(name,poster) in enumerate(posters):
        row,col=divmod(j+2,4)
        x,y=gap+col*dx,gap+row*dy
        image.paste(poster,(x,y),mask)
        line(x+3,y+h+29,f'{j+1:02}',28,label)
        line(x+61,y+h+29,name,33)
    image.save(ROOT/'demo/components.jpg', quality=91, subsampling=0, optimize=True)


def card(number,key,spec,still,animation):
    name=spec['name']
    group,query,tip=GUIDE[key]
    example=spec['example']
    snippet={'visual':dict(query=query, pick=key, reason=tip, params=example)}
    # Make sure examples copied in the browser still work with the real planner.
    _, shots=visual.design(dict(scenes=[snippet]))
    assert shots[0]['pick']==key
    prompt=f'这期视频里，请用「{name}」组件（{key}）。{tip}根据本期内容重新设计文字和画面。'
    fields=lambda key:' · '.join(spec[key])
    slots=bool(set(spec['optional']+spec['required']).intersection(visual.SLOTS))
    hint='可嵌入自绘' if slots else ''
    keywords=' '.join([key,name,group,query,tip,hint,*spec['cues'],visual.EXTRA.get(key,''),
                      json.dumps(example,ensure_ascii=False)])
    data=json.dumps(snippet,ensure_ascii=False,indent=2)
    return f'''<article data-key="{key}" data-name="{name}" data-group="{group}" data-art="{int(slots)}" data-search="{escape(keywords)}">
<button class="preview" aria-label="查看{name}的参数"><img width="480" height="270" alt="{escape(example['heading'])}"
src="{uri(still,'JPEG',quality=90,subsampling=0,optimize=True)}" data-anim="{animation}"></button>
<h2><span>{number:02}</span> {name}<small>{hint}</small></h2>
<p>{tip}</p>
<div class="actions"><button class="copy">复制给助手</button><button class="params">看参数 <span aria-hidden="true">↗</span></button></div>
<template><span>{escape(prompt)}</span><code>{escape(data)}</code>
<p>必填　{fields('required')}<br>可选　{fields('optional')}</p></template>
</article>'''


PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<title>视觉组件库 · 友聊剪辑</title>
<style>
:root{--ink:#122035;--muted:#536372;--paper:#faf8f1;--rule:#d4d9d3;--mint:#d6f4e9;--teal:#0a6658}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
header,main,footer{width:min(1220px,92%);margin:auto}
header,.title,nav,.actions,.row,footer{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
header{padding:19px 0;border-bottom:1px solid var(--rule)}
.logo{display:flex;align-items:center;gap:10px;font-weight:800;font-size:20px}
h1,h2,p{margin:0}
h1{font-size:clamp(36px,4.2vw,58px);letter-spacing:-.04em;line-height:1.3;margin-bottom:8px}
p,small,footer,output{color:var(--muted)}
small,footer,output{font-size:14px;font-weight:400}
.title{margin:34px 0 24px;align-items:flex-end}
.search{display:flex;width:min(100%,366px);padding:10px 15px;align-items:center;gap:10px;border:1px solid #a8b3b9;border-radius:14px;background:#fff}
.search:focus-within,button:focus-visible,textarea:focus-visible{outline:3px solid #d06f39;outline-offset:3px}
input,button,textarea{font:inherit;color:inherit}
input{border:0;width:100%;background:transparent;outline:none;min-width:0}
button{border:0;border-radius:10px;padding:9px 14px;background:transparent;cursor:pointer;font-size:15px;font-weight:600}
button:hover{background:#e7ece5}
#motion{border:1px solid var(--rule);display:flex;align-items:center;gap:9px}
#motion::before{content:"";height:13px;width:4px;border-inline:4px solid var(--teal)}
#motion[aria-pressed=false]::before{border:7px solid transparent;border-left:11px solid var(--teal);width:0;height:0;margin-right:-5px}
nav{margin-bottom:24px}
#filters{display:flex;flex-wrap:wrap;gap:5px}
#filters button[aria-pressed=true]{background:var(--ink);color:white}
#gallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:36px 24px}
article{display:flex;flex-direction:column;min-width:0}
img{display:block;width:100%;height:auto;aspect-ratio:16/9;background:var(--ink);border-radius:14px}
.preview{padding:0;border-radius:14px}
.preview:hover{outline:3px solid #84c7ac;outline-offset:3px}
h2{font-size:22px;display:flex;align-items:center;gap:10px;margin:13px 0 4px}
h2 span{font:600 15px ui-monospace,monospace;color:var(--teal)}
h2 small{color:var(--teal);font-size:13px;margin-left:auto}
article p{font-size:15px;margin-bottom:13px}
.actions{justify-content:flex-start;gap:5px;margin-top:auto}
.actions button{padding:7px 13px;font-size:14px}
.copy,#again{background:var(--mint);color:#075646}
.copy:hover,#again:hover{background:#b9ebda}
.params{color:var(--muted)}
#nothing{text-align:center;padding:70px 10px}
#nothing button{margin-top:20px;background:var(--ink);color:white}
footer{margin-top:42px;padding:22px 0 36px;border-top:1px solid var(--rule)}
dialog{border:0;width:min(94%,540px);max-height:92dvh;padding:22px;background:var(--paper);color:var(--ink);border-radius:20px}
dialog::backdrop{background:#101e35b8}
body:has(dialog[open]){overflow:hidden}
dialog h2{margin:0}
dialog img{margin:15px auto 10px;max-width:480px}
dialog p{font-size:14px;overflow-wrap:anywhere}
dialog h3{margin:15px 0 4px;font-size:16px}
textarea{resize:vertical;width:100%;height:145px;border-radius:10px;border:1px solid var(--rule);padding:10px;font:14px/1.5 ui-monospace,monospace;margin:10px 0;background:#fff}
#message{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;box-shadow:0 3px 14px #0d19351c;padding:10px 18px;border-radius:10px;max-width:94vw;width:max-content}
#message:empty{display:none}
@media(max-width:950px){#gallery{grid-template-columns:repeat(2,minmax(0,1fr))}.search{width:100%}}
@media(max-width:615px){#gallery{grid-template-columns:1fr;row-gap:30px}.logo small{display:none}.title{margin:25px 0 16px}#filters button{padding:7px 10px}nav{gap:10px;margin-bottom:14px}dialog{padding:15px}}
</style>
</head>
<body>
<header>
<div class="logo"><svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="10" fill="#122035"/><path d="M9 10v14l10-7z" fill="#6de1bd"/><path d="M23 11v12" stroke="#ffd17f" stroke-width="4" stroke-linecap="round"/></svg>友聊剪辑 <small>YouliaoCut</small></div>
<button id="motion" aria-pressed="false">播放动画</button>
</header>
<main>
<div class="title"><div><h1>视觉组件库</h1>
<p>挑一张喜欢的画面，点「复制给助手」，和选题一起发给 AI。</p></div>
<label class="search"><svg width="24" height="24" viewBox="0 0 24 24" stroke="#536372" stroke-width="2" fill="none" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>
<input type="search" id="query" placeholder="搜动作或用途，如放大、占比" aria-label="搜索画面"></label></div>
<nav aria-label="按用途筛选"><div id="filters">
<button aria-pressed="true">全部</button><button aria-pressed="false">首尾</button><button aria-pressed="false">解释</button><button aria-pressed="false">资料</button><button aria-pressed="false">故事</button><button aria-pressed="false">可嵌入自绘</button>
</div><output id="count" aria-live="polite"></output></nav>
<section id="gallery" aria-label="组件预览">
<!--CARDS-->
</section>
<section id="nothing" hidden><b>暂时没有匹配的组件</b><p>换个关键词，或请助手直接画出你想要的场景。</p><button id="reset">显示全部</button></section>
</main>
<footer><span>所有示例均由随包绘图工具生成，可离线查看。</span><span>实际成片另有旁白、字幕和镜头衔接。</span></footer>
<dialog aria-labelledby="name"><div class="row"><h2 id="name"></h2><button id="close">关闭 ×</button></div>
<img id="big" alt=""><div id="fields"></div>
<h3 id="kind"></h3><p id="hint"></p><textarea id="payload" readonly spellcheck="false" aria-labelledby="kind"></textarea>
<div class="row"><button id="again">复制参数</button><output id="result" aria-live="polite"></output></div>
</dialog>
<div id="message" role="status"></div>
<script>
const $=s=>document.querySelector(s), cards=[...document.querySelectorAll('article')];
const filters=[...document.querySelectorAll('#filters button')], motion=$('#motion'), query=$('#query');
const reduced=matchMedia('(prefers-reduced-motion: reduce)'), dialog=$('dialog'), payload=$('#payload');
const setMotion=enabled=>{
  motion.setAttribute('aria-pressed',String(enabled));
  motion.textContent=enabled?'暂停动画':'播放动画';
  for(const card of cards){
    const img=card.querySelector('img');
    if(!img.dataset.still) img.dataset.still=img.src;
    img.src=enabled?img.dataset.anim:img.dataset.still;
  }
};
setMotion(!reduced.matches);
motion.onclick=()=>setMotion(motion.getAttribute('aria-pressed')!=='true');
reduced.addEventListener('change',()=>setMotion(!reduced.matches));
function filter(){
  const group=$('#filters [aria-pressed=true]').textContent;
  const keys=query.value.toLowerCase().trim().split(/\s+/);
  let shown=0;
  for(const card of cards){
    const d=card.dataset;
    const fits=group==='全部'||d.group===group||(group==='可嵌入自绘'&&d.art==='1');
    card.hidden=!(fits&&keys.every(k=>d.search.toLowerCase().includes(k)));
    if(!card.hidden)shown++;
  }
  $('#nothing').hidden=!!shown;
  $('#count').textContent=shown+' / '+cards.length+' 个组件';
}
filters.forEach(b=>b.onclick=()=>{
  filters.forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
  filter();
});
query.oninput=filter;
$('#reset').onclick=()=>{query.value='';filters[0].click();query.focus()};
filter();
function detail(card,params=true){
  const content=card.querySelector('template').content;
  $('#name').textContent=card.dataset.name+' · '+card.dataset.key;
  $('#big').src=card.querySelector('img').src;
  $('#big').alt=card.querySelector('img').alt;
  $('#fields').replaceChildren(content.querySelector('p').cloneNode(true));
  $('#fields').hidden=!params;
  $('#kind').textContent=params?'分镜参数示例':'给助手的话';
  $('#hint').textContent=params?'这是一个镜头的 visual 字段示例。按本期内容改写后使用。':'和选题一起发给助手即可。';
  payload.value=content.querySelector(params?'code':'span').textContent;
  $('#again').textContent=params?'复制参数':'复制给助手';
  $('#result').textContent='';
  dialog.showModal();
  dialog.scrollTop=0;
}
$('#close').onclick=()=>dialog.close();
let timer;
async function copy(text,card){
  try{
    await navigator.clipboard.writeText(text);
    if(dialog.open){$('#result').textContent='已复制';return}
    $('#message').textContent='已复制，和选题一起发给助手';
    clearTimeout(timer);timer=setTimeout(()=>$('#message').textContent='',2400);
  }catch{
    if(!dialog.open)detail(card,false);
    payload.focus();payload.select();
    $('#result').textContent='文字已选中，请手动复制';
  }
}
for(const card of cards){
  card.querySelector('.copy').onclick=()=>copy(card.querySelector('template').content.querySelector('span').textContent,card);
  card.querySelector('.params').onclick=card.querySelector('.preview').onclick=()=>detail(card);
}
$('#again').onclick=()=>copy(payload.value);
</script>
</body></html>
'''


def main():
    cards, posters = [], []
    for n,(key,spec) in enumerate(components.CATALOG.items(), 1):
        still,animation = render(key,spec['example'])
        posters.append((spec['name'],still))
        cards.append(card(n,key,spec,still,animation))
    overview(posters)
    (ROOT/'视觉组件库.html').write_text(PAGE.replace('<!--CARDS-->', '\n'.join(cards)),encoding='utf-8')


if __name__=='__main__':
    main()
