"""Build a local, read-only A/B viewer for two completed YouliaoCut episodes."""
from __future__ import annotations

import argparse
from array import array
from collections import Counter
import hashlib
from html import escape
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote
import wave

PAGE = '配音对照.html'
WAV = '旁白对听.wav'
SOURCES = {'api':'本轮新合成','batch':'本批续做','cache':'读取缓存','local':'本机合成','unknown':'未记录来源'}
ALIGNMENT = {'word':'按字词对齐','single':'整镜一条字幕','interpolated':'词内插值','estimated':'依停顿估算'}


def esc(value):
    return escape(str(value),quote=True)


def href(out,p):
    return quote(Path(os.path.relpath(p,out)).as_posix(),safe='/.-_')


def link(out,p,label):
    return f'<a href="{href(out,p)}" target="_blank" rel="noopener">{esc(label)} ↗</a>' if p.is_file() else ''


def read(root,name,optional=False):
    p=root/name
    if optional and not p.is_file():
        return {}
    d=json.loads(p.read_text(encoding='utf-8-sig'))
    if not isinstance(d,dict):
        raise ValueError(f'{name} 结构错误')
    return d


def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):
            h.update(block)
    return h.hexdigest()


def timevalue(number):
    if type(number) not in (float,int) or not math.isfinite(number) or number<0:
        raise ValueError('时间记录应是有限非负数')
    return number


def version(folder):
    n=read(folder,'check.json',True).get('version','')
    return 'v'+n.lstrip('v') if n else '未记录版本'


def measure(pcm):
    """Display true peak magnitudes in fixed units. The WAV stream is untouched."""
    samples=array('h',pcm)
    if sys.byteorder!='little':
        samples.byteswap()
    if not samples:
        raise ValueError('这一镜没有音频')
    n=len(samples)
    rms=math.sqrt(sum(v*v for v in samples)/n)
    label=f'{20*math.log10(rms/32768):.1f} dBFS' if rms else '静音'
    segments=[]
    for i in range(150):
        block=samples[n*i//150:n*(i+1)//150]
        amplitude=max((abs(v) for v in block),default=0)
        h=max(.5,amplitude*30/32768)
        segments.append(f'M{i*3+1} {31-h:.1f}v{2*h:.1f}')
    return label,''.join(segments)


class Episode:
    def __init__(self,p,letter):
        self.path=p.resolve()
        self.side=letter
        self.tag=version(self.path)
        self.voice=read(p,'voice.json')
        self.timeline=tl=read(p,'build/timeline.json')
        self.track=p/'build/narration.wav'
        self.film=p/'build/film.mp4'
        self.poster=next((x for x in (p/'frames/01-1-2.jpg',p/'build/cover.jpg') if x.is_file()),None)
        if self.film.is_file() and self.voice.get('film_sha256') and sha256(self.film)!=self.voice['film_sha256']:
            raise ValueError(f'{letter} 的成片指纹和配音记录不一致')
        self.scenes=tl['scenes']
        self.shots=self.voice['shots']
        if not self.shots or len(self.shots)!=len(self.scenes):
            raise ValueError(f'{letter} 配音与视频镜数不同')
        self.fps=timevalue(tl['fps'])
        if not self.fps:
            raise ValueError('片速不可为零')
        self.duration=tl['frames']/self.fps
        self.parts=[]
        self.origins=[]
        self.evidence=read(p,'配音凭证.json',True)
        if self.evidence and self.evidence.get('narration_sha256')!=sha256(self.track):
            raise ValueError(f'{letter} 的配音凭证与工程干声不符')
        self.levels=[]
        self.waveforms=[]
        self.title=tl.get('title') or self.voice.get('title') or '旁白试听'
        self.engine=self.voice.get('engine') or '未记录引擎'
        self.speaker=self.voice.get('speaker') or '未记录音色'
        sid=self.voice.get('sid')
        if sid is not None:self.speaker+=f' · {sid} 号'
        with wave.open(str(self.track),'rb') as wav:
            self.rate=wav.getframerate()
            if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getcomptype()!='NONE':
                raise ValueError(f'{letter} 的干声必须为单声道 16 位 PCM')
            if abs(wav.getnframes()/self.rate-self.duration)>1/self.fps:
                raise ValueError(f'{letter} 的干声和时间线长度不一致')
            prior=0
            for i,(s,x) in enumerate(zip(self.scenes,self.shots),1):
                a,b=timevalue(x['start']),timevalue(x['end'])
                tm=s['timing']
                if (x['shot']!=i or s.get('number',i)!=i or x['text']!=s['text'] or
                        b<=a or abs(a-tm['start_frame']/self.fps)>.00001 or
                        abs(b-tm['end_frame']/self.fps)>.00001 or round(a*self.rate)!=prior):
                    raise ValueError(f'{letter} 第 {i} 镜的配音、分镜或时码不符')
                prior=round(b*self.rate)
                if i==len(self.shots) and abs(prior-wav.getnframes())>1:
                    raise ValueError('最后一镜时间与干声不符')
                data=wav.readframes(prior-round(a*self.rate))
                if abs(len(data)//2-(prior-round(a*self.rate)))>1:
                    raise ValueError('干声文件提前终止')
                rms,peaks=measure(data)
                self.parts.append(data)
                self.levels.append(rms)
                self.waveforms.append(peaks)
                take=x.get('take') or {}
                fallback='local' if tm.get('mode')=='local' else 'unknown'
                source=take.get('source',fallback)
                if source not in SOURCES:source='unknown'
                if tm.get('mode')=='local' and source not in ('local','unknown'):
                    raise ValueError(f'{letter} 第 {i} 镜本机音轨与合成记录冲突')
                if tm.get('mode')=='doubao' and source=='local':
                    raise ValueError(f'{letter} 第 {i} 镜云端音轨与合成记录冲突')
                self.origins.append(source)

        if self.evidence:
            proofs=self.evidence.get('shots',[])
            if len(proofs)!=len(self.shots) or Counter(self.origins)!=self.evidence.get('counts'):
                raise ValueError(f'{letter} 的凭证和配音记录来源统计不一致')
            for i,(row,take) in enumerate(zip(self.shots,proofs),1):
                if (take.get('shot')!=i or take.get('text_sha256')!=hashlib.sha256(row['text'].encode()).hexdigest()
                        or take.get('source')!=self.origins[i-1] or
                        take.get('audio_sha256')!=(row.get('take') or {}).get('audio_sha256')):
                    raise ValueError(f'{letter} 第 {i} 镜的凭证和配音记录不一致')

    def source_summary(self):
        counts=Counter(self.origins)
        line=' · '.join(f'{SOURCES[k]} {counts[k]} 镜' for k in SOURCES if counts[k])
        if self.evidence.get('mode')=='story':
            line=f"整篇 1 条录音 · 新请求 {self.evidence['new_api']} 次 · "+line
        return line+('　·　干声与凭证一致' if self.evidence else '')

    def interval(self,i):
        x=self.shots[i]
        return f'{x["start"]:.6f},{x["end"]:.6f}'

    def controls(self,out):
        poster=f'poster="{href(out,self.poster)}"' if self.poster else ''
        side=self.side
        video=(f'<video controls playsinline preload="metadata" src="{href(out,self.film)}" {poster} aria-label="{side} 版成片"></video>'
              if self.film.is_file() else '<div class="no-film">该工程未导出正片，可单独听旁白</div>')
        action='<button data-action="film">▶ 看这一镜</button>' if self.film.is_file() else ''
        links=''.join(link(out,self.path/name,label) for name,label in [
            ('连读台.html','连读台'),('复听台.html','复听台'),('配音凭证.json','配音凭证'),('选镜台.html','选镜台'),
            ('配音台.html','配音台'),('素材署名.txt','素材署名'),('build/film.mp4','原片')])
        return f'''<section class="player {side}" data-side="{side}">
        <header><div class="letter">{side}</div><div class="title"><b>{esc(self.tag)}　{esc(self.engine)}</b>
        <small>{esc(self.speaker)}　·　{self.duration:.2f} 秒</small></div></header>
        {video}
        <audio preload="metadata" src="{href(out,self.track)}"></audio>
        <div class="controls"><button class="main" data-action="dry">▶ 听这一镜旁白</button>{action}</div>
        <p class="sources">{esc(self.source_summary())}</p><footer>{links}</footer></section>'''

    def detail(self,i):
        x=self.shots[i]
        tm=self.scenes[i]['timing']
        d=x.get('direction') or {}
        take=x.get('take') or {}
        a,b=x['start'],x['end']
        dur=b-a
        end=timevalue(tm.get('speech_end',b))
        tail=max(0,b-end)
        han=len(re.findall(r'[一-鿿]',x['text']))
        cps=f'{han/(end-a):.1f} 字/秒' if han and end>a else '未计字速'
        em=d.get('emotion') or x.get('delivery') or '未记录语气'
        focus=d.get('instruction') or x.get('reason') or ''
        speed=d.get('speed')
        if type(speed) in (float,int) and speed>0:
            em+=f'　·　目标语速 {speed:g} 倍'
        cues=[]
        for j,cc in enumerate(self.scenes[i].get('cues',[]),1):
            l=max(a,timevalue(cc['start']))
            r=min(b,timevalue(cc['end']))
            if r>l:
                cues.append(f'<button data-line="{l:.6f},{r:.6f}" aria-label="听 {self.side} 版第 {j} 条字幕"><span>▶　{l:.2f}</span>{esc(cc["text"])}</button>')
        sound=x.get('sound') or {}
        effect=f"拟音在全片 {timevalue(sound['at']):.3f} 秒进入" if sound.get('at') is not None else '此镜未加拟音'
        extra=[]
        if x.get('alignment') in ALIGNMENT:
            extra.append(ALIGNMENT[x['alignment']])
        extra.append(SOURCES[self.origins[i]])
        media_hash=take.get('audio_sha256')
        if isinstance(media_hash,str) and re.fullmatch(r'[0-9a-fA-F]{64}',media_hash):
            extra.append('音频指纹 '+media_hash[:12]+'…')
        if take.get('created_utc'):
            extra.append('记录时间 '+str(take['created_utc']))
        metrics=[('起止',f'{a:.2f} – {b:.2f} 秒'),('镜长',f'{dur:.2f} 秒'),('字速',cps),
            ('录音后补白',f'{tail*1000:.0f} 毫秒'),('干声均方根',self.levels[i])]
        metrics_html=''.join(f'<div><dt>{k}</dt><dd>{esc(v)}</dd></div>' for k,v in metrics)
        warnings=''.join(f'<p class="warn">{esc(v)}</p>' for v in x.get('warnings') or [])
        return f'''<section class="detail {self.side}" data-side="{self.side}">
        <div class="line"><h3>{self.side}　{esc(em)}</h3><button data-action="dry">▶ 听整镜</button></div>
        <p>{esc(focus)}</p>
        <svg viewBox="0 0 450 62" preserveAspectRatio="none" role="img" aria-label="这一镜的干声音量变化">
        <path d="{self.waveforms[i]}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>
        <dl>{metrics_html}</dl>
        <div class="cues">{''.join(cues)}</div>
        <p>{esc(effect)}</p>
        <small>{'　·　'.join(esc(v) for v in extra)}</small>{warnings}</section>'''


def compile_ab(a,b):
    if a.rate!=b.rate:
        raise ValueError('两版采样率不同，不能无损拼接')
    indices=sorted({0,len(a.shots)//2,len(a.shots)-1})
    one=b''.join(a.parts[i] for i in indices)
    two=b''.join(b.parts[i] for i in indices)
    return one+b'\x00\x00'*a.rate+two,len(one)/(a.rate*2)+1,'、'.join(str(k+1) for k in indices)


def page(a,b,out,split,selection):
    rail=[]
    sections=[]
    for k,(x,y) in enumerate(zip(a.shots,b.shots)):
        heading=b.scenes[k].get('heading') or y['text'][:12]
        thumb=b.path/f'frames/{k+1:02}-1-2.jpg'
        poster=f'<img src="{href(out,thumb)}" alt="">' if thumb.is_file() else ''
        rail.append(f'''<button class="shot" data-a="{a.interval(k)}" data-b="{b.interval(k)}" aria-pressed="{"true" if not k else "false"}" aria-controls="scene{k}">
         {poster}<span>{k+1:02}</span><b>{esc(heading)}</b></button>''')
        if x['text']==y['text']:
            subtitle=f'<h2>{esc(y["text"])}</h2>'
        else:
            subtitle=f'<p class="warn">本镜两版文字有变化</p><h2>A　{esc(x["text"])}</h2><h2>B　{esc(y["text"])}</h2>'
        sections.append(f'''<article id="scene{k}"{"" if not k else " hidden"}><div class="over">第 {k+1:02} 镜</div>{subtitle}
        <div class="pair">{a.detail(k)}{b.detail(k)}</div></article>''')
    matches=sum(x['text']==y['text'] for x,y in zip(a.shots,b.shots))
    title=esc(b.title)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><title>{title} · 配音对照</title><style>{STYLE}</style></head>
<body><main>
<div id="mast"><div id="moon"></div><div><div class="over">YOULIAOCUT　/　配音对照</div>
<h1>{title}</h1></div><div id="meta">两版 {len(b.shots)} 镜 · {matches} 镜同稿<br>{esc(a.tag)}　→　{esc(b.tag)}</div></div>
<section id="ab"><div><b>先听旁白　·　第 {selection} 镜</b>
<p><span class="A">A 版</span> 先播，间隔一秒。<span class="B">B 版</span> 从 {split:.2f} 秒开始。</p></div>
<audio controls id="compare" preload="metadata" src="{WAV}" aria-label="先听 A，再听 B"></audio></section>
<div class="pair">{a.controls(out)}{b.controls(out)}</div>
<div id="state"><span role="status" id="status">选择下方任一镜，对比同一段旁白。</span><button id="stop" type="button">■　停止</button></div>
<nav aria-label="选择分镜">{''.join(rail)}</nav>
{''.join(sections)}
<details><summary>怎样读这些数据</summary>
<p>两段对听从各自工程的 narration.wav 直接截取，保留镜尾和原有音量。画面按钮播放成片混音，旁白按钮播放干声。两版分别按自己的时间轴跳转，不变速。点击字幕可按字幕时间试听，换字处可能包含相邻音节。</p>
<p>字速按汉字数除以记载的发声跨度估算，含句间等待。录音后补白只统计程序在录音后补的时间。自然换气可在复听台或连读台核对。波形按每镜等分的 150 个区间显示峰值。均方根包含镜内停顿和镜尾。两项音量数据都不能直接衡量真人感。</p>
<p>语气和目标语速来自配音设计。真正的听感请对照录音。来源按各镜的生成记录显示。「本批续做」指同一配音批次中已经完成的段落。云端音色名称本身无法证明本次重新合成。</p>
</details></main><script>{SCRIPT}</script></body></html>'''


STYLE=r"""
*{box-sizing:border-box}
:root{--paper:#edf1f7;--dim:#b3bfd1;--panel:#172335;--line:#31435a;--sky:#8eddd5;--sand:#ffc880}
body{margin:0;background:#0b1421;color:var(--paper);font:15px/1.66 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1180px;width:94%;margin:0 auto;padding:32px 0 46px}
#mast,.line,#state,.controls,header,footer,#ab{display:flex;align-items:center;gap:12px}#mast{margin:0 0 22px}#meta{margin-left:auto;text-align:right;color:var(--dim);font-size:13px}
#moon{width:48px;height:48px;border-radius:50%;background:radial-gradient(circle at 65% 28%,#fffbe8,#ffd795 72%);box-shadow:0 0 36px #ffce7540;flex:none}
h1,h2,h3,p,dd{margin:0}h1{font-size:clamp(24px,3vw,32px);line-height:1.33;letter-spacing:.025em}h2{font-size:21px;line-height:1.5;margin:4px 0 16px;font-weight:550}
h3{color:var(--tone);font-size:16px;overflow-wrap:anywhere}h1,b,p,small{overflow-wrap:anywhere}
.over{font-size:11px;letter-spacing:.15em;color:#95accc;font-weight:650}
#state,#ab,.line{justify-content:space-between}
#state{position:sticky;top:0;z-index:1;background:#0b1421f7;padding:10px 0;color:var(--dim);font-size:14px}
#state button{flex:none}
button,a,summary{touch-action:manipulation}button,summary{font:inherit;cursor:pointer}button{background:#202f45;color:inherit;border:1px solid var(--line);border-radius:10px;padding:6px 15px;transition:background .15s}button:hover{background:#324965}
button:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid var(--sky);outline-offset:2px}
a{text-decoration:none;color:var(--tone,var(--sky))}a:hover{text-decoration:underline}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.A{--tone:var(--sand)}.B{--tone:var(--sky)}p .A,p .B{color:var(--tone)}
.player,.detail,#ab{background:var(--panel);border:1px solid #263750;border-radius:16px;overflow:hidden}
header{padding:12px 16px}.title b{display:block;line-height:1.45}.letter{display:grid;place-items:center;color:#111c2e;background:var(--tone);border-radius:10px;font-weight:800;font-size:18px;width:36px;height:36px;flex:none}
small,p,details,dt{color:var(--dim)}.player small{display:block}
video,.no-film{aspect-ratio:16/9;background:#04070c;width:100%;display:block}.no-film{display:grid;place-items:center}
.controls{padding:14px 16px 8px;gap:8px;flex-wrap:wrap}.controls button{flex:1 0 auto}.main{color:#10202a;background:var(--tone);font-weight:650;border-color:transparent}.main:hover{background:#ecf6fe}
.sources,footer{padding:0 16px 8px;font-size:13px}footer{flex-wrap:wrap;gap:5px 15px;padding-bottom:14px}
#ab{padding:12px 18px;margin-bottom:18px;gap:16px;background:#17273b}#ab audio{width:min(46%,440px);height:42px}#ab p{font-size:14px}
nav{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:8px;margin:4px 0 26px}
.shot{padding:0;overflow:hidden;text-align:left;position:relative;display:block}.shot img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover}.shot span{padding:3px 7px;display:inline-block;color:var(--sky);font-size:12px}
.shot img+span{position:absolute;top:3px;left:4px;border-radius:5px;background:#0e1829da}
.shot b{display:block;padding:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px;font-weight:500}
.shot[aria-pressed=true]{border-color:var(--sky);background:#224450;color:#fff;box-shadow:0 0 0 1px var(--sky)}
.detail{padding:18px}.line button{color:var(--tone);flex:none}.detail p{margin:8px 0;font-size:14px}
svg{width:100%;height:64px;color:var(--tone);display:block;margin:8px 0;background:#101c2b;border-radius:8px}
dl{font-size:13px;display:grid;grid-template-columns:repeat(3,1fr);margin:15px 0;gap:8px}
dd{font-size:14px}.cues{display:grid;gap:5px}.cues button{text-align:left;padding:6px 10px}.cues span{font-size:12px;color:var(--tone);display:inline-block;min-width:80px}
details{margin-top:24px;border-top:1px solid var(--line);padding:16px 0;font-size:14px}details p{margin-top:10px}summary{color:var(--paper)}p.warn{color:#ffd39d}
@media(max-width:900px){nav{grid-template-columns:repeat(4,minmax(0,1fr))}dl{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:680px){main{padding-top:17px}#moon{width:34px;height:34px}#mast{flex-wrap:wrap;gap:8px}#meta{display:none}.pair{grid-template-columns:1fr;gap:12px}#ab{align-items:stretch;flex-direction:column}#ab audio{width:100%}.shot b{font-size:12px;padding:6px 4px}.shot img+span{padding:0 5px}#state{font-size:13px}h2{font-size:18px}.detail{padding:12px}.controls{padding:10px;flex-wrap:wrap}footer{gap:4px 11px}.line{gap:5px}.line button{padding:4px 8px}}
"""
SCRIPT=r"""
'use strict';
const one=s=>document.querySelector(s);
const all=s=>Array.from(document.querySelectorAll(s));
const statusNode=one('#status');
const players=all('audio, video');
const tabs=all('.shot');
let selected=0, pending=null, timing=0;
const show=t=>{statusNode.textContent=t};
const windowOf=(side)=>tabs[selected].dataset[side.toLowerCase()].split(',').map(Number);
const player=(side,mode)=>one('.player.'+side+' '+(mode==='dry'?'audio':'video'));

function stop(msg){
  pending=null;
  clearInterval(timing); timing=0;
  players.forEach(el=>{if(!el.paused)el.pause()});
  if(msg)show(msg);
}
function select(i){
  stop();
  selected=i;
  tabs.forEach((tab,j)=>{
    tab.setAttribute('aria-pressed',String(j===i));
    document.getElementById(tab.getAttribute('aria-controls')).hidden=j!==i;
  });
  for(const side of ['A','B']){
    const v=player(side,'film');
    if(v)v.currentTime=windowOf(side)[0];
  }
  show('已选第 '+(i+1)+' 镜。点 A 或 B 的按钮试听。');
}
function clip(side,mode,range){
  stop();
  const m=player(side,mode);
  if(!m)return;
  const [from,to]=range||windowOf(side);
  const label=side+' 版 · 第 '+(selected+1)+' 镜 · '+(range?'单条字幕':mode==='dry'?'旁白':'成片');
  const ticket={m,from,to,label};
  pending=ticket;
  m.currentTime=from;
  if(mode==='dry'&&player(side,'film'))player(side,'film').currentTime=from;
  const check=()=>{
    if(pending!==ticket||m.paused||m.seeking)return;
    if(m.currentTime>=to-0.006){
      stop(label+'，播放结束。');
    }else{
      show(label+'　'+Math.max(0,m.currentTime-from).toFixed(1)+' / '+(to-from).toFixed(1)+' 秒');
    }
  };
  timing=setInterval(check,12);
  show(label+'，准备播放…');
  m.play().catch(()=>{if(pending===ticket)stop('播放未开始，请检查音视频文件是否仍在原工程。')});
}
players.forEach(m=>{
  m.addEventListener('play',()=>{
    if(m.paused)return;
    if(pending&&pending.m===m&&players.some(x=>x!==m&&!x.paused))return;
    if(!pending||pending.m!==m){
      clearInterval(timing);timing=0;pending=null;
      show(m.id==='compare'?'连听两版旁白，先播 A，再播 B。':m.closest('.player').dataset.side+' 版 · 成片自由播放');
    }
    players.forEach(x=>{if(x!==m&&!x.paused)x.pause()});
  });
  m.addEventListener('ended',()=>{
    if(pending&&pending.m===m)stop(pending.label+'，播放结束。');
    else if(!pending)show('播放结束。');
  });
  m.addEventListener('pause',()=>{
    if(!m.paused||m.ended||players.some(x=>x!==m&&!x.paused))return;
    if(pending&&pending.m===m)show(pending.label+'，已暂停。');
  });
  m.addEventListener('seeking',()=>{
    if(pending&&pending.m===m&&m.tagName==='VIDEO'&&
       (m.currentTime<pending.from-.05||m.currentTime>pending.to+.05)){
      clearInterval(timing);timing=0;pending=null;show('成片自由播放');
    }
  });
  m.addEventListener('error',()=>{
    if(pending&&pending.m===m)stop('找不到音视频文件，请检查工程位置。');
  });
});
tabs.forEach((tab,i)=>tab.onclick=()=>select(i));
all('[data-action],[data-line]').forEach(b=>b.onclick=()=>{
  const side=b.closest('[data-side]').dataset.side;
  clip(side,b.dataset.action||'dry',b.dataset.line?b.dataset.line.split(',').map(Number):null);
});
one('#stop').onclick=()=>stop('已停止。');
document.addEventListener('keydown',e=>{if(e.key==='Escape')stop('已停止。')});
"""


def build(old,new,out):
    a=Episode(old,'A')
    b=Episode(new,'B')
    if len(a.shots)!=len(b.shots):
        raise ValueError('两版镜数不同，无法按照镜号配对')
    raw,split,which=compile_ab(a,b)
    html=page(a,b,out,split,which)
    if any(out==p.path or p.path in out.parents for p in (a,b)):
        raise ValueError('为保护原片，请把比较页输出到工程之外')
    import compare_flow
    blind = (any(x.evidence.get('mode')=='story' for x in (a,b))
             and 2<=len(a.shots)<=30 and a.rate==b.rate==24000
             and max(a.duration,b.duration)<=180
             and all(x['text']==y['text'] for x,y in zip(a.shots,b.shots)))
    files = (PAGE,WAV,compare_flow.PAGE) if blind else (PAGE,WAV)
    if any((out/name).exists() for name in files):
        raise ValueError('对照结果已存在，请指定新的输出目录')
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        temp=Path(tmp)
        if blind:
            compare_flow.write(a,b,temp)
            html=html.replace('<section id="ab">','<p><a href="连读盲听.html">先盲听换镜和整篇，再揭晓版本 ↗</a></p><section id="ab">')
        (temp/PAGE).write_text(html,encoding='utf-8')
        with wave.open(str(temp/WAV),'wb') as output:
            output.setparams((1,2,a.rate,0,'NONE','NONE'))
            output.writeframes(raw)
        (temp/WAV).replace(out/WAV)
        if blind:
            (temp/compare_flow.PAGE).replace(out/compare_flow.PAGE)
            print(out/compare_flow.PAGE)
        (temp/PAGE).replace(out/PAGE)
    print(f'A　{a.engine}　{a.source_summary()}')
    print(f'B　{b.engine}　{b.source_summary()}')
    print(f'B 版于 {split:.2f} 秒开始，合计 {len(raw)/(2*a.rate):.2f} 秒')
    print(out/PAGE)
    print(out/WAV)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old',type=Path)
    parser.add_argument('new',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    try:
        build(args.old.resolve(),args.new.resolve(),args.out.resolve())
    except (ValueError,KeyError,IndexError,TypeError,AttributeError,OSError,wave.Error,EOFError) as exc:
        parser.error(f'请检查完整的工程文件和配音记录。{exc}')
