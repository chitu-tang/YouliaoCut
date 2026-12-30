"""Per-phrase voice direction with token timing. Never rewrite the displayed script."""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
import re
import tempfile
import wave

import numpy as np

import director
import plan
from voice_model import RATE

STYLES={'talk':'日常讲述','story':'故事','explain':'讲解'}
# label, rate, register shift in semitones, level in dB, default gap in ms
TONES={
    'clear':('讲清楚',1.,0.,0.,175),
    'warm':('亲切',.985,.13,-.2,215),
    'curious':('好奇发问',.975,.35,.15,295),
    'gentle':('放轻声音',.94,-.24,-1.1,265),
    'surprise':('意外',1.025,.58,.55,240),
    'bright':('轻快',1.045,.26,.25,155),
    'firm':('肯定',.955,-.28,.50,220),
    'contrast':('转折对照',.98,.10,.35,185),
}
# Base rates normalise inherently different defaults, not the viewer's player speed.
DEFAULTS={'story':3,'explain':69,'talk':34}
NATURAL_DEFAULTS={'story':33,'explain':58,'talk':19}
# Calibrated on sustained speech, not the former isolated short takes.
NATURAL_RATES={19:.94,33:1.10,58:1.02}
RATES={3:1.11,4:1.16,15:1.26,26:1.23,34:1.22,58:1.17,69:1.3,89:1.22,99:1.15}
QUESTION=re.compile('[?？]')
END=re.compile(r'[。！？?!；;]|(?<!\d)\.(?!\d)')
BREAK=re.compile('[，,、：:]')


def _fields(x,allowed,label):
    if not isinstance(x,dict) or set(x)-set(allowed.split()):
        raise ValueError(f'{label} 只支持 {allowed}')


def _speed(x):
    if type(x) not in (int,float) or not .85<=x<=1.18:
        raise ValueError('配音 speed 范围为 0.85 至 1.18')
    return x


def configure(source,mode=None,speaker=None,style=None,*,natural=False):
    if not natural and 'dubbing' not in source and mode is None and speaker is None and style is None:
        return source
    opt=source.get('dubbing',{})
    _fields(opt,'mode style speaker speed readings natural emotion continuity','dubbing')
    if 'continuity' in opt:
        from continuous import validate
        validate(opt['continuity'])
    if type(opt.get('emotion',False))!=bool:
        raise ValueError('dubbing.emotion 必须是布尔值')
    if type(natural)!=bool or type(opt.get('natural',False))!=bool:
        raise ValueError('dubbing.natural 只接受 true 或 false')
    opt=dict(opt)
    if natural:
        if mode=='off':raise ValueError('本机连读与关闭配音不能同时使用')
        # Entering this profile from a legacy plan deliberately changes its
        # baseline. Reopening an already directed natural plan is idempotent.
        if not opt.get('natural'):
            opt.pop('speaker',None)
            opt.pop('speed',None)
        opt.update(mode='auto',natural=True)
    if mode is not None:opt['mode']=mode
    if speaker is not None:opt['speaker']=speaker
    if style is not None:opt['style']=style
    if opt.get('mode','auto') not in ('auto','off'):raise ValueError('dubbing.mode 只支持 auto 或 off')
    if opt.get('style','auto') not in (*STYLES,'auto'):raise ValueError('dubbing.style 可选 auto、talk、story、explain')
    sid=opt.get('speaker','auto')
    if sid!='auto' and not (type(sid)==int and 3<=sid<=102):
        raise ValueError('dubbing.speaker 可选 auto 或 3 至 102 的整数')
    _speed(opt.get('speed',1))
    readings=opt.get('readings',{})
    if (not isinstance(readings,dict) or len(readings)>50 or
        any(not isinstance(v,str) or not isinstance(k,str) or len(k)!=len(v)
            or not re.fullmatch('[一-鿿]{1,12}',k) or not re.fullmatch('[一-鿿]{1,12}',v)
            for k,v in readings.items())):
        raise ValueError('读音对照需要等长的中文词语')
    return dict(source,dubbing=opt)


def enabled(data):
    return 'dubbing' in data and configure(data)['dubbing'].get('mode','auto')=='auto'


def _lines(scene):
    """Return the original text position of each caption's first spoken character."""
    cc=scene.get('captions') or plan.split_lines(scene['text'])
    plain=director._plain
    t=scene['text']
    if plain(''.join(cc))!=plain(t) or not all(plain(c) for c in cc):
        raise ValueError('配音要求每一条字幕都有内容，并与口播一致')
    starts=[0]
    for j in range(1,len(cc)):
        key=plain(''.join(cc[:j]))
        k=next((i for i in range(starts[-1]+1,len(t)) if plain(t[:i])==key),None)
        if k is None:raise ValueError('字幕请勿切开小数或复合字符')
        while k<len(t) and not plain(t[k]) and t[k] not in '+-−':k+=1
        if k==len(t):raise ValueError('末条字幕缺少口播')
        starts.append(k)
    return starts


def _auto_tone(t,kind,style):
    if QUESTION.search(t):return 'curious'
    if re.match('咦|哎|没想到|原来|忽然|突然|居然',t):return 'surprise'
    if re.match('可[是却]|但|不过|然而|偏偏|换到|反过来|背面',t):return 'contrast'
    if kind=='answer' or re.match('所以|当然|答案|这就是|一共',t):return 'firm'
    if re.match('等|慢慢|轻轻|悄悄|小声|对不起',t):return 'gentle'
    if re.match('瞧|快看|试试|盯住|看[，,]',t) or '！' in t:return 'bright'
    if kind=='turn':return 'contrast'
    if kind=='hook':return 'bright'
    if kind=='close':return 'warm'
    return 'warm' if style=='story' else 'clear'


def _check_note(note,where):
    if 'tone' in note and note['tone'] not in tuple(TONES):
        raise ValueError(where+' 的 tone 无效，见 DUBBING.md')
    _speed(note.get('speed',1))
    word=note.get('focus','')
    if not isinstance(word,str) or len(word)>24 or word and (not word.isprintable() or not word.strip()):
        raise ValueError(where+' 的重读词无效')


def _script(scene,style,index):
    """Group syntactic clauses. A line wrap alone must never insert a breath."""
    starts=_lines(scene)
    where=f'第 {index} 镜 delivery'
    spec=scene.get('delivery',{})
    _fields(spec,'tone speed focus reason cues acting',where)
    _check_note(spec,where)
    reason=spec.get('reason','')
    if not isinstance(reason,str) or len(reason)>180 or reason and not reason.isprintable():
        raise ValueError(where+' 的 reason 应是一句简短说明')
    cues=spec.get('cues',[])
    if not isinstance(cues,list) or len(cues)>len(starts):raise ValueError(where+' 的 cues 应为调整项列表')
    overrides={}
    for item in cues:
        _fields(item,'cue tone speed focus pause_ms',where)
        _check_note(item,where)
        n=item.get('cue')
        if type(n)!=int or not 1<=n<=len(starts) or n in overrides:
            raise ValueError(where+' 的 cue 从 1 开始，不能重复或越界')
        if 'pause_ms' in item:
            ms=item['pause_ms']
            if type(ms)!=int or not 0<=ms<=1200 or n==len(starts):
                raise ValueError(where+' 请在非末条字幕后安排 0 到 1200 毫秒停顿，镜尾用 beat.hold')
        overrides[n]=item
    t=scene['text']
    kind=scene.get('beat',{}).get('kind','')
    cuts={0,len(t)}
    for n in overrides:
        note=overrides[n]
        if any(k in note for k in ('speed','tone','focus')):cuts.add(starts[n-1])
        if n<len(starts):cuts.add(starts[n])
    for n,k in enumerate(starts[1:],1):
        prev=t[starts[n-1]:k]
        if END.search(prev[-3:]):cuts.add(k)
    # Preserve continuity across short commas. Break long chains on a real clause.
    borders=sorted(cuts)
    for a,b in zip(borders,borders[1:]):
        p=a
        for match in re.finditer('[，。、；,;！!？?]',t[a:b]):
            q=a+match.end()
            if q-p>=10 and b-p>18 and b-q>=4:
                cuts.add(q)
                p=q
        if b-p>92:raise ValueError(where+' 有过长的无标点句，请先按意思分句')
    borders=sorted(cuts)
    groups=[]
    notices=[]
    for a,b in zip(borders,borders[1:]):
        text=t[a:b]
        n=max(i for i,k in enumerate(starts,1) if k<=a)
        local=overrides.get(n,{})
        tone=local.get('tone',spec.get('tone',_auto_tone(text,kind,style)))
        label,pace,pitch,gain,gap=TONES[tone]
        if BREAK.search(text[-2:]):gap=130 if style!='story' else 155
        if text[-1:] in ('。','.') and kind=='explain':gap=160
        k=next((i for i,v in enumerate(starts) if v==b),None)
        gap=overrides.get(k,{}).get('pause_ms',gap) if b<len(t) else 0
        focus=local.get('focus') or spec.get('focus','')
        if not focus or focus not in text:
            focus=next((w for w in scene.get('emphasis',[]) if w and w in text),'')
        if not director._plain(text):raise ValueError(where+' 不能单独合成标点')
        groups.append(dict(text=text,a=a,b=b,tone=label,key=tone,pitch=pitch,gain=gain,
                           speed=pace*local.get('speed',spec.get('speed',1)),pause_ms=gap,focus=focus))
    for note in [spec,*cues]:
        if note.get('focus') and not any(r['focus']==note['focus'] for r in groups):
            notices.append('重读词「'+note['focus']+'」未在对应采用稿中匹配，未强加重音')
    return dict(starts=starts,groups=groups,reason=reason or
                '按实际采用稿的语义和标点断句，按模型发音时长定位字幕。',warnings=notices)


def _join(item,scene):
    """Let one inference retain intonation across related clauses.

    Keep explicitly timed gaps and local speed instructions. Do not restart
    synthesis for a comma, a line break, a focus word or a tone label.
    """
    notes=scene.get('delivery',{}).get('cues',[])
    starts=item['starts']
    stops={starts[n['cue']]:n['pause_ms'] for n in notes if 'pause_ms' in n}
    for note in notes:
        if 'speed' in note:
            idx=note['cue']-1
            stops.setdefault(starts[idx],0)
            if idx+1<len(starts):stops.setdefault(starts[idx+1],0)
    blocks=[]
    for g in item['groups']:
        if (not blocks or g['a'] in stops or
                g['b']-blocks[-1][0]['a']>62):
            blocks.append([])
        blocks[-1].append(g)
    joined=[]
    for i,block in enumerate(blocks):
        raw=''.join(g['text'] for g in block)
        span=sum(len(g['text']) for g in block)
        pace=sum(len(g['text'])*g['speed'] for g in block)/span
        gain=sum(len(g['text'])*g['gain'] for g in block)/span
        last=block[-1]
        # Preserve an explicitly marked focus. Finer prosody comes from
        # model context and punctuation, never a prescribed pitch contour.
        focus=next((g['focus'] for g in block if g['focus']),'')
        pause=0 if i==len(blocks)-1 else stops.get(last['b'],last['pause_ms'])
        joined.append(dict(a=block[0]['a'],b=last['b'],text=raw,key='natural',
           tone='连读 · '+' / '.join(dict.fromkeys(g['tone'] for g in block)),
           pitch=0.,gain=round(gain*.65,3),speed=pace,pause_ms=pause,focus=focus))
    warnings=list(item['warnings'])
    for block in blocks:
        foci=list(dict.fromkeys(g['focus'] for g in block if g['focus']))
        if len(foci)>1:
            warnings.append('连读只轻提第一个焦点「'+foci[0]+'」，其余词语交给模型处理')
    return dict(item,groups=joined,warnings=warnings,
                contextual=not any('speed' in n for n in notes))


def compile_plan(data):
    if not enabled(data):return None
    opt=data['dubbing']
    if 'track' in data or any(set(s)&{'audio','video','marks','start','end','caption_start','caption_end'} for s in data['scenes']):
        raise ValueError('智能配音只处理新合成的旁白，已有录音或剪点请用原声入口')
    style=opt.get('style','auto')
    if style=='auto':
        style={'story':'story','math':'explain','research':'explain'}.get(data.get('editorial',{}).get('mode'),'talk')
    speaker=opt.get('speaker','auto')
    natural=opt.get('natural',False)
    if speaker=='auto':speaker=(NATURAL_DEFAULTS if natural else DEFAULTS)[style]
    items=[_script(s,style,i) for i,s in enumerate(data['scenes'],1)]
    cfg=dict(style=style,sid=speaker,speed=opt.get('speed',1),readings=opt.get('readings',{}),items=items)
    if natural:
        cfg['natural']=True
        cfg['items']=[_join(item,s) for item,s in zip(items,data['scenes'])]
    if opt.get('emotion'):
        import emotion
        emotion.attach(cfg,data['scenes'])
        from continuous import direction
        cfg['story_direction']=direction(cfg,opt.get('continuity',{}))
    return cfg


def _speech_bounds(samples):
    # Preserve breaths and fricatives. Remove only low-energy model padding at
    # the two outside edges, not a single sample between spoken syllables.
    block=RATE//200
    n=len(samples)//block
    if n<3:raise ValueError('未生成足够语音')
    env=np.sqrt(np.mean(samples[:n*block].astype(float).reshape(n,block)**2,axis=1))
    heard=np.flatnonzero(env>max(.0014,float(np.percentile(env,92))*.014))
    if not len(heard):raise ValueError('该句没有检出有效人声')
    return max(0,(int(heard[0])-5)*block),min(len(samples),(int(heard[-1])+9)*block)


def _shape(pcm,starts,group):
    """Smooth, bounded changes to register, dynamics and focus, with a time map."""
    lo,hi=_speech_bounds(pcm)
    x=pcm[lo:hi].astype(float)
    # Work with a feed-forward frequency curve. Small changes retain the
    # lexical tone of Mandarin better than flattening it to a target pitch.
    u=np.linspace(0,1,len(x))
    shift=group['pitch']
    tone=group['key']
    contour={'curious':.75,'surprise':.38,'bright':.24,'firm':-.46,'gentle':-.22}.get(tone,0.)
    ending=np.clip((u-.72)/.28,0.,1.)
    register=shift+contour*(1-np.cos(np.pi*ending))*.5
    envelope=np.zeros_like(u)
    word=group['focus']
    a=group['text'].find(word)
    if word and a>=0:
        left=next((v-lo for k,v in starts.items() if k>=a),0)
        right=next((v-lo for k,v in starts.items() if k>=a+len(word)),len(x))
        left=max(0,min(left,len(x)-1))
        right=max(left+1,min(right,len(x)))
        width=min(RATE*.07,(right-left)*.35)
        pos=np.arange(len(x))
        envelope=np.clip(np.minimum(pos-left+width*.4,right-pos+width*.4)/width,0,1)
        envelope=.5-.5*np.cos(np.pi*envelope)
        if tone!='natural':register+=.22*envelope
    # Derive the sample index of every token after the smooth resampling.
    durations=np.exp2(-register/12)
    clock=np.cumsum(durations)-durations
    sample=np.arange(max(1,int(round(clock[-1]+durations[-1]))))
    active=x[np.abs(x)>.005]
    if not len(active):raise ValueError('该句没有非静音样本')
    power=float(np.sqrt(np.mean(active**2)))
    # Conservative phrase levelling. Leave room for the separately mixed Foley.
    norm=min(3.5,.123/max(.01,power))
    natural=tone=='natural'
    accent=.65 if natural else 1.45
    x=x*norm*10**((group['gain']+accent*envelope)/20)
    if not natural:x=np.interp(sample,clock,x)
    peak=np.abs(x)
    x=np.sign(x)*np.where(peak>.73,.73+.143*np.tanh((peak-.73)/.143),peak)
    fade=min(RATE//300,len(x)//3)
    if fade:
        x[:fade]*=np.linspace(0,1,fade)
        x[-fade:]*=np.linspace(1,0,fade)
    times={k:round(float(clock[max(0,min(len(clock)-1,v-lo))])) for k,v in starts.items()}
    return np.rint(x*32767).astype('<i2'),times


def _breath(samples,starts,boundary):
    """Only split at a confirmed quiet window next to the target punctuation."""
    onset=starts.get(boundary)
    previous=starts.get(boundary-2)
    if onset is None or previous is None:return None
    block=RATE//200
    lo=max(previous+RATE//20,onset-round(.36*RATE))
    hi=min(len(samples),onset+RATE//50)
    count=(hi-lo)//block
    if count<5:return None
    levels=np.sqrt(np.mean(samples[lo:lo+count*block].astype(float).reshape(count,block)**2,axis=1))
    # Twenty-five milliseconds below -58 dBFS. Never cut through a voiced
    # syllable to meet a target gap. Fall back to separate synthesis instead.
    edges=np.flatnonzero(np.diff(np.r_[False,levels<.00125,False]))
    safe=[(a,b) for a,b in zip(edges[::2],edges[1::2]) if b-a>=5]
    if not safe:return None
    a,b=max(safe,key=lambda pair:pair[1]-pair[0])
    return lo+(a+b)*block//2


def _takes(engine,config,item):
    groups=item['groups']
    sid=config['sid']
    natural=config.get('natural',False)
    base=(NATURAL_RATES.get(sid,1.04) if natural else RATES.get(sid,1.2))
    # The free engine cannot take a natural-language instruction. Use the
    # directed pace, preserving a little of the contour within each line.
    def rate(g):
        pace=g['speed']
        if 'direction' in item:
            pace=item['direction']['speed']*(1+.35*(pace-1))
        return max(.78,min(1.55,pace*config['speed']*base))
    text=''.join(g['text'] for g in groups)
    if (natural and item.get('contextual') and 1<len(groups)<=6 and len(text)<=62
            and all(END.search(g['text'][-1:]) for g in groups[:-1])):
        # Synthesize adjacent phrases together. A short instruction can
        # otherwise acquire an extra trailing sound in an isolated take.
        speed=sum(len(g['text'])*rate(g) for g in groups)/len(text)
        pcm,offsets=engine.take(text,sid,speed,config['readings'],natural=True)
        cuts=[_breath(pcm,offsets,g['b']) for g in groups[:-1]]
        if all(c is not None for c in cuts):
            for group,a,b in zip(groups,[0,*cuts],[*cuts,len(pcm)]):
                local={k-group['a']:max(0,v-a) for k,v in offsets.items()
                       if group['a']<=k<group['b']}
                yield group,speed,pcm[a:b],local,True
            return
    for group in groups:
        speed=rate(group)
        factor=speed/2**(group['pitch']/12)
        options={'natural':True} if natural else {}
        raw,starts=engine.take(group['text'],sid,factor,config['readings'],**options)
        yield group,speed,raw,starts,False


def perform(engine,config,item):
    chunks=[];rows=[];offsets={}
    sid=config['sid']
    cursor=0
    for group,speed,raw,starts,shared in _takes(engine,config,item):
        text=group['text']
        pcm,clock=_shape(raw,starts,group)
        if len(pcm)<RATE*.12:raise ValueError('发声过短，请将相邻短语连起来读')
        start=cursor
        for i,pos in clock.items():offsets[group['a']+i]=start+pos
        # The actual onset of each separately voiced phrase is known.
        offsets[group['a']]=start
        chunks.append(pcm)
        cursor+=len(pcm)
        row=dict(text=text,start=round(start/RATE,6),end=round(cursor/RATE,6),
                 speed=round(speed,4),pitch=group['pitch'],tone=group['tone'],gain=group['gain'],
                 focus=group['focus'],pause_ms=group['pause_ms'])
        if config.get('natural'):row['shared_take']=shared
        rows.append(row)
        gap=group['pause_ms']*(RATE//1000)
        if gap:
            chunks.append(np.zeros(gap,dtype='<i2'))
            cursor+=gap
    take=np.concatenate(chunks)
    markers=[0.]
    for pos in item['starts'][1:]:
        onset=next((v for k,v in offsets.items() if k>=pos),None)
        if onset is None:raise ValueError('无法对齐其中一条字幕，请核对分句')
        # Slight anticipation lets the subtitle and entrance precede speech.
        markers.append(round(onset/RATE-.04,6))
    if any(a>=b for a,b in zip(markers,markers[1:])) or markers[-1]>=len(take)/RATE:
        raise ValueError('无法分辨相邻两行字幕起点，请合并或重新断句')
    detail=dict(phrases=rows,marks=markers,reason=item['reason'],warnings=item['warnings'],
                speaker=engine.names[str(sid)],sid=sid,style=STYLES[config['style']])
    if config.get('natural'):
        detail['engine']='Kokoro 中文 1.1 · 本机连读'
        detail['natural']=True
    return take,detail


def prepare(scenes,out,fps,config,*,performer=None):
    """One take per shot. Keep the timing map relative to the shot for later retiming."""
    if performer is None:
        from voice_model import Engine
        engine=Engine()
    frame=0; timeline=[]
    wav=out/'narration.wav'
    if len(config['items'])!=len(scenes):raise ValueError('配音和镜头数量不同')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        file=Path(tmp)/'take.wav'
        with wave.open(str(file),'wb') as out_wav:
            out_wav.setparams((1,2,RATE,0,'NONE','NONE'))
            for i,(s,item) in enumerate(zip(scenes,config['items']),1):
                print(f'配音 {i:02}/{len(scenes)}    {len(item["groups"])} 句',flush=True)
                try:take,delivery=perform(engine,config,item) if performer is None else performer(item)
                except (ValueError,RuntimeError) as exc:raise ValueError(f'第 {i} 镜配音未完成。{exc}') from exc
                if 'direction' in item:
                    delivery.setdefault('direction',item['direction'])
                    if performer is None and 'take' not in delivery:
                        import hashlib
                        delivery['take']=dict(source='local',model=delivery.get('engine','Kokoro'),
                                              audio_sha256=hashlib.sha256(take.tobytes()).hexdigest())
                end=frame*(RATE//fps)+len(take)
                pause=s.get('pause',.65 if i==len(scenes) else .18)
                last=math.ceil((end+round(pause*RATE))/(RATE//fps))
                timeline.append(dict(start_frame=frame,end_frame=last,speech_end=end/RATE,mode='local' if performer is None or delivery.get('take',{}).get('source')=='local' else 'doubao',delivery=delivery))
                out_wav.writeframesraw(take.tobytes())
                out_wav.writeframesraw(bytes((last*(RATE//fps)-end)*2))
                frame=last
        file.replace(wav)
    return timeline,wav


def report(folder,info,preview):
    import voice_view
    import cut
    fps=info['fps']
    shots=[]
    for i,s in enumerate(info['scenes'],1):
        tm=s['timing']
        detail=tm['delivery']
        start=tm['start_frame']/fps
        groups=[dict(row,start=round(start+row['start'],6),end=round(start+row['end'],6))
                for row in detail['phrases']]
        issues=list(detail['warnings'])
        if ''.join(r['text'] for r in groups)!=s['text']:
            raise ValueError('逐句配音与采用稿不符')
        if abs(groups[-1]['end']-tm['speech_end'])>.0001:raise ValueError('配音末句计时不符')
        for j,row in enumerate(groups,1):
            words=len(re.findall(r'[一-鿿]',row['text']))
            if words>=6 and words/(row['end']-row['start'])>6.7:
                issues.append(f'第 {j} 句语速较密，建议复听')
        sound=s.get('beat',{}).get('sound_actual') or dict(name='off',at=None,duration=0,reason='未加导演拟音')
        shots.append(dict(shot=i,start=round(start,6),end=round(tm['end_frame']/fps,6),text=s['text'],
                     phrases=groups,delivery=' → '.join(dict.fromkeys(r['tone'] for r in groups)),
                     reason=detail['reason'],warnings=issues,sound=sound))
        if 'direction' in detail:
            shots[-1].update(direction=detail['direction'],take=detail['take'])
        if 'alignment' in detail:
            shots[-1]['alignment']=detail['alignment']
    summary=dict(shots=len(shots),phrases=sum(len(r['phrases']) for r in shots),
                 sounds=sum(r['sound']['name']!='off' for r in shots),
                 breaks=sum(g['pause_ms']>0 for r in shots for g in r['phrases']))
    first=info['scenes'][0]['timing']['delivery']
    record=dict(title=info['title'],preview=preview,engine=first.get('engine','Kokoro 中文 1.1'),speaker=first['speaker'],
                sid=first['sid'],style=first['style'],fps=fps,seconds=round(info['frames']/fps,6),
                summary=summary,shots=shots,warnings=[])
    if first.get('direction'):
        record['emotion']=True
        record['warnings'].append('逐镜情绪是导演意图，请到复听台听实际效果。')
        if 'voice_id' not in first:
            record['warnings'].append('本机只执行连读、停顿、重音和语速，不能直接执行自然语言表演指令。')
    if first.get('natural'):
        record['natural']=True
        record['warnings'].append('本机连读不做后期移调。语气由标点、上下文、语速和音量共同影响。停顿数只统计额外插入的静音。')
    if 'voice_id' in first:
        record.update(voice_id=first['voice_id'],provider='doubao',model_id='doubao-seed-tts-3.0')
        if first.get('story_direction'):
            record['story_direction']=first['story_direction']
            record['warnings'].append('豆包语音为 AI 合成。全篇共用一条原声，逐镜说明仅作复听目标。停顿数不含朗读自带的停顿。发布前请核对标识要求。')
        else:
            record['warnings'].append('豆包语音为 AI 合成。每镜自然连读，句内停顿未单独计数。发布前请核对标识要求。')
    if not preview:record['film_sha256']=cut.digest(folder/'build/film.mp4')
    (folder/'voice.json').write_text(json.dumps(record,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    voice_view.write(folder,record)
    print(f"配音完成    {record['speaker']}    {summary['phrases']} 句    {summary['breaks']} 处句间停顿    {summary['sounds']} 处拟音")
    for row in shots:
        for note in row['warnings']:print('复听提示',row['shot'],note)
    return dict(**summary,speaker=first['speaker'],style=first['style'])
