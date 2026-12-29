"""Text, local-media and caption planning. No remote calls or model required."""
from __future__ import annotations
import json
import math
from pathlib import Path
import re
import wave
from array import array
import sys
import branding

KINDS = {
    'chat': ('发来', '消息', '微信', '问我', '朋友说', '回复', '对话', 'message'),
    'clock': ('点钟', '闹钟', '熬夜', '半夜', '分钟', '时钟', '睡觉', '晚睡', '小时', '时间', 'clock'),
    'paper': ('文献', '报告', '调查', '研究', '证据', '论文', '资料', '访谈', 'study'),
    'compare': ('以前', '现在', '一边', '反过来', '区别', '比较', '还是', '差别', '但是', 'versus'),
    'chapter': ('第一', '第二', '接下来', '最后', '第三', '开始', '步骤', 'chapter'),
    'moon': ('晚上', '星星', '月亮', '明天', '安静', '晚安', '夜里', '夜晚', 'night'),
    'focus': ('为什么', '怎么', '吗', '？', '?', 'why'),
}
ALL = {*KINDS, 'diagram', 'list', 'bars', 'stat', 'image', 'video', 'quote', 'cover', 'dog', 'bed', 'kitchen', 'feed', 'daily', 'turn'}
PUNCT='。，？、！；：…,.?!:; 　'
def split_lines(txt, limit=16):
    """Break on sentence/phrase boundaries, then bound the longest line."""
    rows=[]
    for part in re.split(r'(?<=[。！？!?；;])|\n|\|',txt):
        part=part.strip()
        while part:
            n=limit if re.search('[一-鿿]',part) else limit*2
            if len(part)<=n:
                rows.append(part)
                break
            idx=max([i+1 for i,c in enumerate(part[:n]) if c in '，、,：: ']+[0])
            if idx<n*.33:
                idx=min(n,math.ceil(len(part)/math.ceil(len(part)/n)))
            if idx<len(part) and part[idx] in PUNCT:
                idx+=1
            rows.append(part[:idx].strip())
            part=part[idx:].strip()
    return [s for s in rows if s]

def project(path):
    path=Path(path)
    text=path.read_text(encoding='utf-8-sig')
    if path.suffix.lower()=='.json':
        data=json.loads(text)
    else:
        title=path.stem
        lines=[]
        for raw in text.strip().splitlines():
            s=raw.strip()
            if s.startswith('# '):
                title=s[2:].strip()
            elif s:
                if len(s)>78:
                    buf=''
                    for piece in split_lines(s,30):
                        if len(buf+piece)>54 and buf:
                            lines.append({'text':buf})
                            buf=''
                        buf+=piece
                    if buf:lines.append({'text':buf})
                else:lines.append({'text':s})
        data={'title':title,'scenes':lines}
    if not isinstance(data,dict) or not isinstance(data.get('scenes'),list) or not data['scenes']:
        raise ValueError('缺少有效的 scenes 或稿件内容为空')
    data.setdefault('title',path.stem)
    data=branding.resolve(data)
    data.setdefault('fps',24)
    if data['fps'] not in (24,25,30) or not isinstance(data['fps'],int):
        raise ValueError('fps 仅支持整数 24、25 或 30')
    import diagram
    return diagram.expand(data)

def decide(scene,i=0,previous=None):
    for media in ('video','image'):
        if scene.get(media):return media,'使用指定的本地素材'
    if scene.get('kind') not in (None,'auto'):
        return scene['kind'],'分镜指定'
    if 'draw' in scene:return 'diagram','自绘图形'
    if scene.get('values'):return 'bars','有数值'
    if scene.get('items'):return 'list','有条目'
    if scene.get('source'):return 'paper','附来源'
    s=scene['text'].casefold()
    scores={k:sum(len(w) for w in words if w in s) for k,words in KINDS.items()}
    best=max(scores,key=scores.get)
    if not scores[best] or previous==best:
        return ('quote' if previous!='quote' else 'focus'),'原句突出或避免相邻重复'
    return best,'命中 '+ '、'.join(w for w in KINDS[best] if w in s)

def plan(data,extras=()):
    out=[]
    for i,src in enumerate(data['scenes']):
        if not isinstance(src,dict) or not isinstance(src.get('text'),str) or not src['text'].strip():
            raise ValueError(f'第 {i+1} 段缺少 text')
        s=dict(src)
        kind,reason=decide(s,i,out[-1]['kind'] if out else None)
        if kind not in ALL and kind not in extras:
            raise ValueError(f'第 {i+1} 段未知画面类型 {kind}')
        if kind=='diagram':
            import diagram
            try:diagram.validate(s)
            except ValueError as exc:raise ValueError(f'第 {i+1} 镜绘图错误 {exc}') from exc
        if kind in ('image','video') and not s.get(kind):
            raise ValueError(f'第 {i+1} 段需填写 {kind} 路径')
        if kind in ('daily','feed','list') and 'items' in s and (not isinstance(s['items'],list) or not 1<=len(s['items'])<=5):
            raise ValueError(f"第 {i+1} 段 items 需要 1 至 5 个条目")
        if (kind=='turn' or 'pair' in s) and (not isinstance(s.get('pair'),list) or len(s['pair'])!=2):
            raise ValueError(f'第 {i+1} 段 pair 需给出两个短语')
        if kind=='bars':
            vals=s.get('values')
            if not isinstance(vals,list) or not 1<=len(vals)<=5 or not all(isinstance(a,(int,float)) and math.isfinite(a) and a>=0 for a in vals):
                raise ValueError('bars 需要 1 至 5 个非负数值')
            if not isinstance(s.get('items'),list) or len(s['items'])!=len(vals):
                raise ValueError('请为每根柱提供一个 items 标签')
        if kind=='list' and not 1<=len(s.get('items',[]))<=5:
            raise ValueError('list 需要 1 至 5 个条目')
        s.update(kind=kind,reason=reason,number=i+1)
        parts=split_lines(s['text'],13)
        s.setdefault('heading', next(iter(parts),s['text']).strip(PUNCT))
        s.setdefault('sub','')
        s.setdefault('channel',data.get('channel',''))
        out.append(s)
    return out

def quiet_times(wav):
    """10ms mean-amplitude envelope; a timing hint, not a transcription."""
    with wave.open(str(wav),'rb') as f:
        n=f.getframerate()//100
        values=array('h',f.readframes(f.getnframes()))
    if sys.byteorder!='little':values.byteswap()
    return [sum(map(abs,values[j:j+n]))/n for j in range(0,len(values),n)]

def captions(s,tm,env,fps):
    start=tm['start_frame']/fps
    span=tm['speech_end']-start
    # SRT 入点和出点相对源片段。重新朗读、静音预览时以新的时长为准。
    timed=tm.get('mode','audio')=='audio' and ('caption_start' in s or 'caption_end' in s)
    if timed:
        a=s.get('caption_start',0)
        b=s.get('caption_end',span)
        if (not all(isinstance(t,(int,float)) and math.isfinite(t) for t in (a,b))
                or not 0<=a<b<=span+1/24000 or a>=span):
            raise ValueError(f"第 {s.get('number','?')} 段的 caption_start 和 caption_end 需在本段音频内递增")
        start+=a
        span=min(b,span)-a
    lines=s.get('captions') or split_lines(s['text'])
    if not all(isinstance(x,str) and x.strip() for x in lines):raise ValueError('字幕不能为空')
    marks=s.get('marks') if tm.get('mode','audio')=='audio' else None
    if tm.get('delivery') and tm.get('mode') in ('local','doubao'):
        marks=tm['delivery']['marks']
    if marks is not None:
        if (len(marks)!=len(lines) or any(not 0<=m<span for m in marks)
            or any(a>=b for a,b in zip(marks,marks[1:]))):
            raise ValueError(f"第 {s['number']} 段 marks 需和字幕逐条对应、递增且在音频范围内")
    else:
        weights=[max(1,len(line.strip(PUNCT)))**.86 for line in lines]
        marks=[0.0]
        for j in range(1,len(lines)):
            ideal=span*sum(weights[:j])/sum(weights)
            margin=min(.34,span/(len(lines)*1.4))
            lo=max(marks[-1]+margin,ideal-.48)
            hi=min(span-(len(lines)-j)*margin,ideal+.48)
            def cost(k):
                # Prefer the quiet gap just ahead of the next onset.
                a=int(start*100)+k
                quiet=sum(env[max(a-5,0):a+1])/6
                return (ideal-k/100)**2+min(1,quiet/260)*.14
            k=min(range(math.ceil(100*lo),math.ceil(100*hi)),key=cost,default=round(100*lo))
            marks.append(max(marks[-1]+.001,min(k/100,span-.001)))
    ends=marks[1:]+[min(tm['end_frame']/fps-start,span if timed else span+.12)]
    return [{'start':round(start+a,3),'end':round(start+b,3),'text':line.strip('，。；、,; ') or line}
            for a,b,line in zip(marks,ends,lines)]
def stamp(v):
    ms=round(v*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
def write_srt(rows,path):
    path.write_text(''.join(f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n\n" for i,c in enumerate(rows,1)),encoding='utf-8')
