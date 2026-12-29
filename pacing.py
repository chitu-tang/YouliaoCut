"""Compile the assistant's editorial choices, then time them against actual speech.

Nothing here predicts audience behaviour. A short reading is considered only
when directing is on. Apart from a few exact greetings, the author supplies it. Keep the source
plan unchanged and validate both readings before any narration or rendering.
"""
from __future__ import annotations

from copy import deepcopy
from difflib import SequenceMatcher
import json
import math
from pathlib import Path
import re
import tempfile
import wave

import numpy as np

import motion
import plan
import rhythm

LABELS = dict(hook='开场', question='提问', show='演示', explain='解释',
              turn='转折', answer='揭晓', close='收尾')
SOUNDS = ('auto','off','tap','snap','air','sweep','drop','paper')
MODES = ('auto','report','off')
# These expressions often change the meaning of a sentence. They are a
# backstop, not a substitute for checking both alternatives against sources.
GUARDS = re.compile(
    r'百分之|至少|至多|以上|以下|超过|不到|大约|可能|有时|通常|大多数|部分|仅|只有|必须|除非|如果|并非|不能|没有|不是|'
    r'不|没|未|勿|别|禁止|严禁|无|非|反而|从未|总是|每|一定|往往|有些|有的|最多|最少|前提|取决于|约|将近|绝对|几乎|'
    r'并不|除外|正负|零下|负|[+＋\-−－]?[0-9０-９]+(?:[.．][0-9０-９]+)?(?:%|％|‰)?|'
    r'[零〇一二三四五六七八九十百千万亿两半]+(?:小时|分钟|秒钟|公里|厘米|毫米|千克|毫升|公斤|点钟|'
    r'[秒米年月天倍个次张度克元岁成条盏颗只滴遍轮圈杯份本升块段套种件根辆枚日周分组页片万人位支行折层吨棵场斤台瓶楼级票步刀首])')
PREFACE = re.compile(r'^(?:大家好|朋友们好|欢迎(?:大家)?来到|今天(?:我们|咱们|我)?(?:就|来|要|想)|这[一期次]+(?:我们|咱们)?(?:就|要|来)|在开始之前|首先让我们)')
MARK = re.compile(r'[a-zA-Z0-9]+|[^\W_a-zA-Z0-9]')


def _size(text):
    return len(MARK.findall(text))


def _line(val, field, limit=180):
    if not isinstance(val,str) or not val.strip() or not val.isprintable() or len(val)>limit:
        raise ValueError(f'{field} 需要 1 到 {limit} 字的单行说明')
    return val.strip()


def _fields(obj, keys, name):
    if not isinstance(obj,dict) or set(obj)-set(keys.split()):
        raise ValueError(f'{name} 应为对象，只支持 {keys}')


def default_kind(s,i,count):
    if not i:return 'hook'
    if i==count-1:return 'close'
    if s.get('role')=='question' or s['text'].endswith(('？','?')):return 'question'
    if s.get('role')=='math' or i==count-2:return 'answer'
    if re.match('可是|没想到|但|偏偏|直到|忽然|不过|原来',s['text']):return 'turn'
    if s.get('role')=='fact':return 'explain'
    return 'show'


def _protected(scene,data,index):
    return (scene.get('role') not in ('question','example','view') or
            'basis' in scene or any(k in scene for k in ('audio','marks','start','end','caption_start','caption_end','video')) or
            any(c.get('scene')==index for c in data.get('math_checks',[])) or
            'track' in data or data.get('editorial',{}).get('mode')=='math' or
            'effects' in scene or 'pause' in scene or scene.get('fade_out') or scene.get('beat',{}).get('lock'))


def _greeting(s,beat):
    # Exact, bounded introductory phrases only. Keep the cue and its purpose.
    if 'short' in beat or beat['kind']!='hook' or not s.get('captions'):return
    match=re.match(r'^(大家好|朋友们好|各位好|大家好呀)[，。！,! ]+',s['text'])
    if not match:return
    first,*rest=s['captions']
    if not first.startswith(match.group(1)):return
    lead=first[len(match.group(1)):].lstrip('。！!，, ')
    if _size(lead)<4:return
    beat['short']=dict(text=s['text'][match.end():],captions=[lead]+rest,
                       why='自动省去句首招呼，保留同条字幕里的具体内容')


def _variant(s,beat,data,i):
    """Return the edit decision, never a free-form patch to the project."""
    import director
    import diagram
    alt=beat.get('short')
    if alt is None and 'short' not in beat:return '',False
    where=f'第 {i} 镜 beat.short'
    _fields(alt,'text captions why',where)
    why=_line(alt.get('why'),where+'.why')
    words=_line(alt.get('text'),where+'.text',220)
    lines=alt.get('captions')
    if not isinstance(lines,list) or not 1<=len(lines)<=40:
        raise ValueError(where+' 需要提供精简稿字幕')
    for line in lines:_line(line,where+'.captions',120)
    if director._plain(''.join(lines))!=director._plain(words) or diagram.missing_glyphs(''.join(lines)):
        raise ValueError(where+' 字幕与短稿不一致或有缺字')
    if _protected(s,data,i):
        return '原稿受保护，不能自动换稿',False
    original=s.get('captions') or plan.split_lines(s['text'])
    if len(lines)!=len(original):
        return '字幕条数改变，须重新编排动作',False
    if (GUARDS.findall(s['text'])!=GUARDS.findall(words)
            or any(GUARDS.findall(a)!=GUARDS.findall(b) for a,b in zip(original,lines))):
        return '数字、条件或语气限定有变化，保留原句',False
    if any((key in s['text'] and key not in words) or
           any(key in a and key not in b for a,b in zip(original,lines))
           for key in s.get('emphasis',())):
        return '短稿遗漏原有强调词',False
    if _size(s['text'])-_size(words)<2:
        return '短稿没有明显缩短',False
    if any(_size(b)<min(3,_size(a)) or _size(b)>max(16,_size(a))
           for a,b in zip(original,lines)):
        return '短稿会造成字幕闪过或局部堆积',False
    if any(q in s['text'] for q in '？?') and not any(q in words for q in '？?'):
        return '短稿丢了原有提问',False
    # A local mismatch check, not a semantic equivalence test.
    overlap=SequenceMatcher(None,director._plain(s['text']),director._plain(words),autojunk=False)
    if overlap.ratio()<.32:
        return '短稿与原句相差过大，需复核原意',False
    if beat['kind']=='hook' and PREFACE.search(words):
        return '短稿开头仍是寒暄，建议直接展示问题',False
    return why,True


def configure(data,mode=None,quiet=False):
    """CLI options win. Old projects and the low-level, user-audio cutter opt out."""
    if 'pacing' not in data and mode is None and not quiet:
        return data
    config=data.get('pacing',{})
    _fields(config,'mode question payoff sound','pacing')
    opt=dict(config)
    if mode is not None:opt['mode']=mode
    if quiet:opt['sound']='off'
    if opt.get('mode','auto') not in MODES or opt.get('sound','auto') not in ('auto','off'):
        raise ValueError('pacing.mode 只支持 auto、report、off，pacing.sound 只支持 auto、off')
    return dict(data,pacing=opt)


def prepare(source):
    """Select voice alternatives once, before TTS. No shot renumbering."""
    data=configure(source)
    if 'pacing' not in data or data['pacing'].get('mode','auto')=='off':
        return data,None
    if any(k in data for k in ('audio','track')) or any(
            any(k in s for k in ('audio','marks','start','end','video','caption_start','caption_end'))
            for s in data['scenes']):
        raise ValueError('导演节奏仅用于本机合成，原声或手工剪点请关闭 pacing')
    chosen=deepcopy(data)
    opt=chosen['pacing']
    mode=opt.setdefault('mode','auto')
    for key in ('question','payoff'):
        if key in opt:_line(opt[key],'pacing.'+key,300)
    decisions=[]
    count=len(chosen['scenes'])
    for i,s in enumerate(chosen['scenes'],1):
        where=f'第 {i} 镜 beat'
        beat=s.setdefault('beat',{})
        _fields(beat,'kind focus cue sound sync hold short lock',where)
        if type(beat.get('lock',False)) is not bool:raise ValueError(where+'.lock 需为布尔值')
        if 'hold' in beat:
            x=beat['hold']
            if type(x) not in (int,float) or not 0<=x<=1.5:
                raise ValueError(where+'.hold 应为 0 到 1.5 秒')
        if beat.get('sync','auto') not in ('auto','start','end'):
            raise ValueError(where+'.sync 只支持 auto、start、end')
        if 'focus' in beat:_line(beat['focus'],where+'.focus')
        kind=beat.setdefault('kind',default_kind(s,i-1,count))
        if not isinstance(kind,str) or kind not in LABELS:
            raise ValueError(where+'.kind 只支持 '+'、'.join(LABELS))
        lines=s.get('captions') or plan.split_lines(s['text'])
        cue=beat.setdefault('cue',1 if kind in ('hook','question','turn') else len(lines))
        if type(cue) is not int or not 1<=cue<=len(lines):
            raise ValueError(where+'.cue 必须是本镜有效的字幕序号，从 1 开始')
        if beat.setdefault('sound','auto') not in SOUNDS:
            raise ValueError(where+'.sound 只支持 '+'、'.join(SOUNDS))
        if opt.get('sound')=='off' or beat.get('lock'):beat['sound']='off'
        if i==1 and not _protected(s,data,i):_greeting(s,beat)
        reason,allowed=_variant(s,beat,data,i)
        short=beat.pop('short',None)
        used=allowed and mode=='auto'
        decisions.append(dict(shot=i,original=s['text'],trim_reason=reason,used=used,
                              candidate=short['text'] if short else '',eligible=allowed))
        if used:
            s.update(text=short['text'].strip(),captions=short['captions'])
    # Re-expand the actual artwork. A shorter narration can change template
    # selection and invalidates the edit if any cue or evidence no longer works.
    import director
    director.unpack(json.dumps(chosen,ensure_ascii=False,allow_nan=False),
                    legacy='editorial' not in chosen)
    return chosen,decisions


def _duration_choice(s,tm,cues,pcm,rate,fps,final):
    """Measure natural silence and whether a late action has time to settle."""
    from review_sound import _levels
    b=s['beat']
    first=tm['start_frame']
    default=tm['end_frame']-first
    speech=tm['speech_end']-first/fps
    if b.get('lock') or 'pause' in s or s.get('effects') or s.get('fade_out') or s['kind'] not in ('diagram','material'):
        return default,0,'保留指定时长、淡出或非图解镜头',{}
    levels=_levels(pcm,rate)
    natural=0.
    if levels:
        audible=np.flatnonzero(levels['env']>levels['quiet']*2)
        if len(audible):natural=max(0,speech-(int(audible[-1])+1)*.01)
    copy=deepcopy(s)
    motion.bind(copy,tm,cues,fps)
    acts=[r for r in rhythm.actions(copy.get('draw',[]),first,default-1) if r['usable']]
    kind=b['kind']
    # Shorter linking passages, room for a viewer to guess or read the answer.
    goal,reason={
        'hook':(.24,'开场直接接入线索'),
        'question':(.53,'提问后让观众先猜'),
        'show':(.26,'演示完成后再切'),
        'explain':(.16,'连续讲解减少空等'),
        'turn':(.44,'让前后差异看得清'),
        'answer':(.65,'答案出现后留出阅读时间'),
        'close':(.70,'结尾留住最后一眼'),
    }[kind]
    if final:goal=max(.65,goal)
    base=max(.09,goal-natural)
    last=cues[-1]
    reading=_size(last['text'])/6.9-(tm['speech_end']-last['start'])
    if reading>base:
        base=reading
        reason='末条字幕较密，延长阅读时间'
    if acts:
        latest=max(r['end_frame'] for r in acts)
        settle=.46 if kind in ('answer','turn','show') else .31
        need=settle+(latest-first)/fps-speech
        if need>base:
            base=need
            reason='末段动作落稳后再切走'
    if kind=='hook' and ('？' in s['text'] or '?' in s['text']):
        base=max(base,.33-natural)
    budget=min(1.15,base)
    # Stop motion after speech plus the old small subtitle tail. Extra frames
    # repeat the pose. Never time-stretch a spoken word or an entrance.
    end=max(2,math.ceil((speech+budget)*fps-1e-7))
    active=max(2,math.ceil((speech+.12)*fps-1e-7))
    hold=max(0,end-active)
    if hold<math.ceil(.12*fps):hold=0
    if 'hold' in b:
        hold=round(b['hold']*fps)
        end=active+hold
        reason='按分镜指定的时长停留'
    return end,hold,reason,dict(natural_tail=round(natural,3),
                   target_gap=round(goal,3),speech=round(speech,4),original_frames=default)


def retime(scenes,timeline,wav,fps):
    """Repack silence at shot boundaries using the same PCM. Work in samples."""
    wav=Path(wav)
    env=plan.quiet_times(wav)
    result=[]
    with tempfile.TemporaryDirectory(dir=wav.parent) as scratch:
        dst=Path(scratch)/'paced.wav'
        with wave.open(str(wav),'rb') as src,wave.open(str(dst),'wb') as out:
            rate=src.getframerate()
            if src.getnchannels()!=1 or src.getsampwidth()!=2 or rate%fps:
                raise ValueError('节奏计算需要本机单声道旁白')
            out.setparams(src.getparams())
            frame=0
            for i,(s,tm) in enumerate(zip(scenes,timeline)):
                if tm['mode'] not in ('local','say','doubao'):
                    raise ValueError('不能自动改变原声时间')
                a=round(tm['start_frame']*rate/fps)
                count=round(tm['speech_end']*rate)-a
                src.setpos(a)
                raw=src.readframes(count)
                cues=plan.captions(s,tm,env,fps)
                length,hold,why,details=_duration_choice(s,tm,cues,np.frombuffer(raw,dtype='<i2'),rate,fps,i==len(scenes)-1)
                gap=length*(rate//fps)-count
                if gap<0 or len(raw)!=count*2:
                    raise ValueError('节奏计算不能剪短或丢失口播')
                out.writeframesraw(raw)
                out.writeframesraw(bytes(gap*2))
                result.append(dict(tm,start_frame=frame,end_frame=frame+length,
                                   speech_end=(frame*(rate//fps)+count)/rate,
                                   hold_frames=hold,pace_reason=why,pace_measure=details))
                frame+=length
        dst.replace(wav)
    return result


def sustain(cues,times,fps):
    """Let the last line remain while the viewer inspects the final pose."""
    for cc,tm in zip(cues,times):
        if tm.get('hold_frames'):
            cc[-1]['end']=round(tm['end_frame']/fps,3)


def _warnings(s,i,actions,old,decision):
    timing=s['timing']
    duration=(timing['end_frame']-timing['start_frame'])/s['_fps']
    warnings=[]
    if i==1:
        if PREFACE.search(s['text']):
            warnings.append('开头有寒暄，试试从具体动作或反常结果说起')
        if s['cues'][s['beat']['cue']-1]['start']>3:
            warnings.append('首个指定看点晚于三秒，检查能否前移')
    if duration>8.5:
        last=timing['start_frame']+s.get('transition_frames',0)
        gap=0
        for action in sorted(actions,key=lambda a:a['start_frame']):
            gap=max(gap,action['start_frame']-last)
            last=max(last,action['end_frame'])
        gap=max(gap,timing['end_frame']-last-timing.get('hold_frames',0))/s['_fps']
        if gap>=4.5 or len(actions)<2:
            warnings.append(f'长镜头内最长约 {gap:.1f} 秒没有已登记动作，复看是否需要拆镜或删重复讲解')
    if old and SequenceMatcher(None,old,s['text']).ratio()>.68:
        warnings.append('与上一镜措辞相似，请检查是否在重复解释')
    if _size(s['text'])/max(.1,duration)>6.5:
        warnings.append('这镜口播较密，优先减少并列说明')
    if decision['candidate'] and not decision['used']:
        warnings.append(('可试用短稿，'+decision['trim_reason']) if decision['eligible'] else decision['trim_reason'])
    return warnings


def report(folder,source,info,preview,decisions):
    """Read only the selected timeline, including any fixes to cue-bound actions."""
    import pace_view
    fps=info['fps']
    opt=source['pacing']
    ed=source.get('editorial',{})
    rows=[]
    warning=[]
    if not any(s['beat']['kind']=='answer' for s in info['scenes']):
        warning.append('没有单列揭晓镜，核对开头的问题有没有得到回答')
    for i,(s,d) in enumerate(zip(info['scenes'],decisions),1):
        b=s['beat']
        tm=s['timing']
        start=tm['start_frame']
        actions=[a for a in rhythm.actions(s.get('draw',[]),start,motion.span(tm)) if a['usable']]
        active=[a for a in actions if a['cue'] and a['cue'][0]<=b['cue']<=a['cue'][1]]
        cue=s['cues'][b['cue']-1]
        action=min((a['start_frame'] for a in active),default=round(cue['start']*fps))
        anchor=max(start+s['transition_frames'],action,math.ceil(cue['start']*fps-1e-6))
        notes=_warnings(dict(s,_fps=fps),i,actions,rows[-1]['text'] if rows else '',d)
        sound=b.get('sound_actual',dict(name='off',at=None,duration=0,reason='只分析，不加拟音'))
        if i==1 and anchor/fps>3 and not any('三秒' in a for a in notes):
            notes.append('首个指定动作晚于三秒，试着先给反常画面')
        if b['kind']=='answer' and s['cues'][b['cue']-1]['start']>info['frames']/fps*.92:
            notes.append('揭晓靠近片尾，检查是否还有时间看懂结果')
        focus=b.get('focus') or s.get('visual',{}).get('query') or cue['text']
        rows.append(dict(**d,kind=b['kind'],label=LABELS[b['kind']],focus=focus,
                         start=round(start/fps,4),end=round(tm['end_frame']/fps,4),
                         text=s['text'],hold=round(tm.get('hold_frames',0)/fps,4),
                         reason=tm.get('pace_reason','只分析，沿用原镜头时长'),
                         measure=tm.get('pace_measure',{}),cue=b['cue'],
                         accent=round(min(tm['end_frame']-1,anchor)/fps,4),
                         sound=sound,warnings=notes))
    summary=dict(shots=len(rows),trimmed=sum(r['used'] for r in rows),
                 saved_chars=sum(_size(r['original'])-_size(r['text']) for r in rows),
                 sounds=sum(r['sound']['name']!='off' for r in rows),
                 holds=sum(r['hold']>0 for r in rows))
    result=dict(title=info['title'],preview=preview,seconds=round(info['frames']/fps,4),
                fps=fps,mode=opt.get('mode','auto'),question=opt.get('question') or ed.get('question',source['title']),
                payoff=opt.get('payoff') or ed.get('angle','请复核结尾'),summary=summary,warnings=warning,shots=rows)
    if not preview:
        import cut
        result['film_sha256']=cut.digest(folder/'build/film.mp4')
        template=Path(__file__).with_name('viewing.html').read_text(encoding='utf-8')
        (folder/'试看片.html').write_text(template.replace('__FILM_SHA256__',result['film_sha256']),encoding='utf-8')
    (folder/'pace.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    pace_view.write(folder,result)
    print(f"导演节奏    精简 {summary['trimmed']} 镜    定格 {summary['holds']} 镜    拟音 {summary['sounds']} 处")
    for note in warning:print('导演提示',note)
    for row in rows:
        for w in row['warnings']:print(f"导演提示    第 {row['shot']} 镜    {w}")
    return summary
