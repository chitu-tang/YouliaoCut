"""A performance plan for the selected cut. Never put stage directions in text."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

# One intention and one focus per beat. Keep the same narrator across all shots.
NOTES = {
    'hook': ('意外', '刚发现有件事不对劲，提起一点好奇，留半拍再问', 1.01),
    'question': ('好奇', '像等对方回答一样轻声发问，句尾稍微扬起', .99),
    'turn': ('转念', '想起另一种可能，前半句说稳，转念处稍停', .98),
    'explain': ('讲述', '像指给身旁的人看，说清变化，相关的词连起来读', 1.),
    'answer': ('恍然', '发现答案时带一点笑意，结论说得从容', .97),
    'close': ('回味', '语气放松，最后一句贴近听众，留一点余韵', .96),
    'show': ('观察', '像一起看着眼前的事物，跟着变化娓娓道来', .99),
    'plain': ('交谈', '像和身边的人聊天，语气自然，句尾轻收', 1.),
}
TONES = {
    'gentle':('轻声','靠近听众轻声说，语速舒缓',.96),
    'curious':NOTES['question'], 'surprise':NOTES['hook'],
    'firm':('笃定','语气平稳，结论落得清楚',.98),
    'contrast':NOTES['turn'], 'bright':('明快','语气轻快，带一点笑意',1.02),
    'warm':('温柔','声音温和，像在身旁轻声交谈',.99), 'clear':NOTES['explain']
}
STYLES={'story':'温柔地讲睡前故事','talk':'像和朋友闲聊','explain':'耐心地讲给一个人听'}


def direct(scene, style):
    """Only the chosen instruction, tempo and script go to synthesis."""
    text=scene['text']
    beat=scene.get('beat',{})
    kind=beat.get('kind','plain')
    spec=scene.get('delivery',{})
    cues=spec.get('cues',[])
    note=spec.get('acting',{})
    if not isinstance(note,dict) or set(note)-{'emotion','instruction','speed'}:
        raise ValueError('delivery.acting 仅接受 emotion、instruction、speed')
    for field,limit in [('emotion',16),('instruction',72)]:
        if field in note:
            value=note[field]
            if not isinstance(value,str) or not value.isprintable() or not value.strip() or len(value)>limit:
                raise ValueError(f'表演说明 {field} 必须是 1 至 {limit} 个可见字符')
    name,action,speed=NOTES.get(kind,NOTES['plain'])
    if spec.get('tone') in TONES and kind not in ('turn','close','answer','question','hook'):
        name,action,speed=TONES[spec['tone']]
    if re.search('[?？]',text) and kind not in ('turn','hook','close'):
        name,action,speed=NOTES['question']
    if kind=='close' and text.endswith(('？','?')):
        name,action,speed='期待','把最后一句轻轻问出来，像还在等回答',.97
    if re.search('你听|听一听|听听看',text):
        name,action,speed='屏息','提醒对方侧耳听，停一下，再轻声接着说',.96
    focus=next((c.get('focus') for c in cues+[spec] if c.get('focus') and c['focus'] in text),'')
    default=STYLES[style]+'，'+action
    if focus:default+='，轻提「'+focus+'」'
    speed=note.get('speed',round(max(.88,min(1.12,speed*spec.get('speed',1))),3))
    if type(speed) not in (float,int) or not .88<=speed<=1.12:
        raise ValueError('表演语速 speed 范围为 0.88 到 1.12')
    return dict(emotion=note.get('emotion',name),instruction=note.get('instruction',default),
                speed=speed,focus=focus,beat=kind,origin='script' if note else 'auto')


def attach(config, scenes):
    for s,item in zip(scenes,config['items']):
        item['direction']=direct(s,config['style'])
    config['emotion']=True


def export(folder,info,preview):
    from cut import digest
    import voice_review
    from collections import Counter
    folder=Path(folder)
    voice=json.loads((folder/'voice.json').read_bytes())
    shots=[]
    for row in voice['shots']:
        shots.append(dict(shot=row['shot'],text_sha256=hashlib.sha256(row['text'].encode()).hexdigest(),
                          direction=row['direction'],alignment=row.get('alignment','local'),**row['take']))
    counts=Counter(s['source'] for s in shots)
    proof=dict(engine=voice['engine'],speaker=voice['speaker'],counts=dict(counts),
               all_new_api=bool(shots) and counts['api']==len(shots),
               narration_sha256=digest(folder/'build/narration.wav'),
               film_sha256=voice.get('film_sha256'),shots=shots)
    # counts refers to covered shots. An entire film may share one request.
    if voice.get('story_direction'):
        proof['new_api']=len({r['request_id'] for r in shots if r['source']=='api'})
        proof.update(mode='story',story_direction=voice['story_direction'])
        if info['scenes'][0]['timing'].get('polished'):
            pauses=json.loads((folder/'停连记录.json').read_bytes())
            proof.update(polished=True,sample_clock='edited',original_pcm_sha256=pauses['original_pcm_sha256'],
                         removed_samples=pauses['removed_samples'],cuts=pauses['cuts'])
        print(f"整篇连读    新请求 {proof['new_api']} 次    1 条原声覆盖 {len(shots)} 镜    来源 {shots[0]['source']}")
    else:
        print(f"逐镜声源    API 新请求 {counts['api']}    同批续做 {counts['batch']}    缓存 {counts['cache']}    本机 {counts['local']}")
    (folder/'配音凭证.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return dict(counts=dict(counts),all_new_api=proof['all_new_api'],review=voice_review.write(folder,info,preview))
