"""One take, optional verified pause edits, then place the pictures."""
from __future__ import annotations

import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import wave

from voice_model import RATE


def validate(opt):
    if not isinstance(opt, dict) or set(opt)-{'instruction','speed'}:
        raise ValueError('dubbing.continuity 只支持 instruction 和 speed')
    if 'instruction' in opt:
        s = opt['instruction']
        if not isinstance(s,str) or not s.strip() or not s.isprintable() or len(s)>100:
            raise ValueError('整篇指导语请控制在 1 到 100 个可显示字符的一行内')
    speed = opt.get('speed',1.)
    if type(speed) not in (float,int) or not .88<=speed<=1.12:
        raise ValueError('整篇语速请用 0.88 到 1.12 之间的数值')


def direction(config,opt):
    """Turn the acting goals into one short prompt, never concatenate per-shot notes."""
    validate(opt)
    style = config['style']
    head = {'talk':'像坐在朋友身旁聊天','explain':'陪身边一个人边看边想，讲清因果',
            'story':'在床边轻声给一个孩子讲故事'}[style]
    items = [item['direction'] for item in config['items']]
    beats = [d for d in items[1:-1] if d['beat'] in ('turn','answer')]
    if not beats and len(items)>2:
        beats = [items[len(items)//2]]
    arc = []
    for d in items[:1]+beats[:1]+items[-1:]:
        if not arc or arc[-1]!=d['emotion']:
            arc.append(d['emotion'])
    prompt = head+'。语气从'+'过渡到'.join(arc)+'。顺着意思往下说，转折时才多停一拍，收尾放松。'
    if len(arc)<2 or len(prompt)>100:
        prompt = head+'。顺着意思往下说，气口有长有短，转折处稍停，收尾放松。'
    return dict(instruction=opt.get('instruction',prompt),
                speed=opt.get('speed',.98 if style=='story' else 1.))


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf-8')


def prepare(scenes,out,fps,config,choice,approval,credential,fresh,resume,listener,*,polish=False):
    import doubao_timing
    from listening import Take
    import story_api
    import story_clock

    if listener is None or listener.limit or not config.get('emotion'):
        raise ValueError('整篇连读需要原声审听，不支持逐镜重配')
    plan = story_api.quote(scenes,config,choice,fresh,resume)
    entry,take = story_api.obtain(plan,approval,credential)
    pcm = doubao_timing._decode(base64.b64decode(entry['mp3'],validate=True))
    if polish:
        import pause_master
        pcm,rows,edits = pause_master.prepare(
            out.parent,pcm,entry['alignment'],config,scenes,fps,take,plan['direction'])
    else:
        rows = story_clock.map_story(pcm,entry['alignment'],config['items'],fps)
    size = RATE//fps
    end = rows[-1]['last']*size
    pad = end-len(pcm)
    if len(rows)!=len(scenes) or not 0<=pad<size:
        raise ValueError('整篇旁白与镜头时间范围不一致')
    direction = plan['direction']
    timeline,parts,shots = [],[],[]
    cursor = 0
    for i,(row,scene,item) in enumerate(zip(rows,scenes,config['items']),1):
        first,last = row['first'],row['last']
        a,b = first*size,min(len(pcm),last*size)
        if a!=cursor or not a<b:
            raise ValueError('整篇分镜采样范围重叠或缺失')
        cursor = b
        sample = pcm[a:b]
        goal = dict(item['direction'],speed=direction['speed'],origin='listening_goal')
        phrase = dict(text=scene['text'],start=0.,end=len(sample)/RATE,tone=goal['emotion'],
                      speed=direction['speed'],pitch=0.,gain=0.,focus=goal['focus'],pause_ms=0)
        detail = dict(engine='豆包语音 3.0',speaker=plan['name'],voice_id=plan['voice'],
                      sid=None,style='整篇连读',phrases=[phrase],marks=row['marks'],
                      alignment=row['alignment'],warnings=row['warnings'],direction=goal,
                      story_direction=direction,reason='整篇录音，镜内复听目标为「'+goal['instruction']+'」',
                      take=dict(take,mode='story',start_sample=a,end_sample=b))
        if polish:
            detail['take'].update(polished=True,sample_clock='edited')
            detail['style']='整篇连读 · 智能停连'
        parts.append(Take(sample,detail,row['words']))
        timeline.append(dict(start_frame=first,end_frame=last,speech_end=b/RATE,mode='doubao',
                             delivery=detail,continuous=True,
                             pace_reason=('停连精修 · ' if polish else '整篇原声 · ')+row['method']))
        if polish:
            timeline[-1]['polished']=True
        shots.append(dict({k:v for k,v in row.items() if k!='words'},shot=i,
                          start_sample=a,end_sample=b,pcm_sha256=_hash(sample.tobytes())))
        print(f"镜头 {i:02}  {first/fps:.3f}–{last/fps:.3f} 秒    {row['method']}    {scene['text']}")
    # Save the master in a single write. No post-processing on the per-shot views.
    wav = out/'narration.wav'
    raw = pcm.tobytes()
    with wave.open(str(wav),'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','NONE'))
        w.writeframes(raw+bytes(2*pad))
    listener.finish(scenes,out,fps,config,parts,continuous=True)
    record = dict(take,mode='story',speaker=plan['name'],direction=direction,
                  new_api=int(take['source']=='api'),text_sha256=_hash(plan['text'].encode()),
                  pcm_sha256=_hash(raw),pcm_samples=len(pcm),rate=RATE,padding_samples=pad,
                  fps=fps,shots=shots)
    if polish:
        record.update(polished=True,sample_clock='edited',original_pcm_sha256=edits['original_pcm_sha256'],
                      original_samples=edits['original_samples'],removed_samples=edits['removed_samples'])
    _save(out.parent/'连读记录.json',record)
    return timeline,wav


def publish(folder,info,preview):
    """Gate publication on the original dry samples and the final picture timing."""
    import story_desk
    path = Path(folder)/'连读记录.json'
    r = json.loads(path.read_bytes())
    with wave.open(str(folder/'build/narration.wav'),'rb') as stream:
        raw = stream.readframes(r['pcm_samples'])
        tail = stream.readframes(stream.getnframes())
        if ((stream.getframerate(),stream.getsampwidth(),stream.getnchannels())!=(RATE,2,1)
                or len(raw)!=2*r['pcm_samples'] or _hash(raw)!=r['pcm_sha256']
                or tail!=bytes(2*r['padding_samples'])
                or stream.getnframes()!=info['frames']*(RATE//info['fps'])):
            raise ValueError('整篇旁白的采样或帧尾发生变化')
    if len(r['shots'])!=len(info['scenes']):
        raise ValueError('整篇镜头数量发生变化')
    for row,s in zip(r['shots'],info['scenes']):
        tm = s['timing']
        take = tm['delivery']['take']
        if (row['first']!=tm['start_frame'] or row['last']!=tm['end_frame']
                or take['request_id']!=r['request_id'] or take['audio_sha256']!=r['audio_sha256']
                or take['edited_pcm_sha256']!=row['pcm_sha256']
                or len(row['marks'])!=len(s['cues'])):
            raise ValueError('镜头与整篇凭证不一致')
        row['cue_times'] = [c['start'] for c in s['cues']]
    summary = dict(new_api=r['new_api'],source=r['source'],original_pcm_verified=True,
                   alignments=dict(Counter(x['alignment'] for x in r['shots'])),
                   padding_samples=r['padding_samples'])
    if r.get('polished'):
        import pause_master
        summary.update(pause_master.publish(folder,info,preview,r,raw))
    r.update(summary)
    _save(path,r)
    story_desk.write(folder,info,preview)
    if r.get('polished'):
        print('整篇原声和停连精修结果逐采样核验通过。请打开「停连台.html」对听。')
    else:
        print('整篇原声逐采样核验通过。请打开「连读台.html」连听换镜前后。')
    return summary
