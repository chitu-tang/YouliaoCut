"""Record post-narration action windows, combinations and edit decisions."""
from __future__ import annotations

from collections import Counter
import json
from PIL import Image, ImageDraw

import art
import motion
import transitions

LABELS=dict(keys='关键帧',pulse='强调',slide='滑入',pop='弹出',trace='描线',orbit='绕行')


def actions(nodes, first, last, path=(), lo=0, hi=1):
    for i,node in enumerate(nodes):
        loc=path+(i,)
        a,b=max(lo,node.get('at',0)),min(hi,node.get('off',1))
        if 'motion' in node:
            m=node['motion']
            start,end=motion.window(node)
            a0,b0=max(a,start),min(b,end)
            # The end of an off window is exclusive, except for default p=1.
            f0=first+round(last*a0)
            f1=first+round(last*b0)
            yield dict(path=list(loc),op=node['op'],type=m['type'],cue=m.get('cue'),
                       start_frame=f0,end_frame=f1,usable=f1>f0,
                       window=[round(start,7),round(end,7)])
            if m['type'] in ('slide','pop','trace'):a=max(a,start)
        if node['op']=='group':
            yield from actions(node['children'],first,last,loc,a,b)


def _pages(movie, rows, folder, fps):
    # One real action per shot, chosen for timing and readability.
    if not rows:return
    ids=sorted({j for item in rows for j in item['samples']})
    frames=transitions._decode(movie,ids)
    for offset in range(0,len(rows),5):
        subset=rows[offset:offset+5]
        page=Image.new('RGB',(1500,30+len(subset)*354),art.OUT)
        d=ImageDraw.Draw(page)
        for i,r in enumerate(subset):
            y=16+i*354
            name=LABELS[r['sample_type']]
            label='第 '+str(r['shot'])+' 镜    '+name
            if r['sample_cue']:label+='    字幕 '+str(r['sample_cue'][0])+' 至 '+str(r['sample_cue'][1])
            art.say(d,(15,y+16),label,23,art.MINT,1230,'lm')
            for j,f in enumerate(r['samples']):
                x=14+496*j
                page.paste(frames[f],(x,y+36))
                art.say(d,(x+4,y+325),f'第 {f} 帧     {f/fps:.2f} 秒',21,art.PALE,440,'lm')
        page.save(folder/('节拍核验.jpg' if not offset else f'节拍核验-{offset//5+1}.jpg'),quality=93,subsampling=0)


def report(data,folder,info,preview):
    if not data.get('orchestration'):return {}
    visual=json.loads((folder/'visual.json').read_text(encoding='utf-8'))['shots']
    rows, notes, warnings=[],['画面编排    按本次实际配音计算，镜号从 1 开始，帧号从 0 开始。',''],[]
    fps=info['fps']
    for scene,design in zip(info['scenes'],visual):
        tm=scene['timing']
        i=scene['number']
        first=tm['start_frame']
        last=tm['end_frame']-first-1
        group=design.get('stage')
        carry=scene.get('bridge')
        parts=list(actions(scene['draw'],first,last))
        row=dict(shot=i,stage=group,actions=parts,bridge=carry,
                 join=scene['transition']['type'],frames=scene['transition_frames'])
        notes += [f"第 {i} 镜   {first/fps:.2f} 秒   {design['query']}",'衔接    '+design['handoff']]
        if group:
            notes.append(f"组合    {group['layout']}    {len(group['parts'])} 个位置    {group['reason']}")
        for part in parts:
            a,b=part['start_frame'],part['end_frame']
            c=part['cue']
            title=LABELS[part['type']]
            cue=f'字幕 {c[0]} 至 {c[1]}' if c else '镜内计时'
            notes.append(f'动作    {title}    {cue}    {a/fps:.2f} 到 {b/fps:.2f} 秒')
            if not part['usable']:warnings.append(f'第 {i} 镜{title}与显示时间不重合或过短')
            elif b<=first+scene['transition_frames']:warnings.append(f'第 {i} 镜{title}在转场内结束，请看接缝')
        valid=[p for p in parts if p['usable']]
        if valid:
            chosen=max(valid,key=lambda v:(bool(v['cue']),v['type'] in ('keys','orbit','trace'),v['end_frame']-v['start_frame']))
            a,b=chosen['start_frame'],chosen['end_frame']
            row.update(sample_type=chosen['type'],sample_cue=chosen['cue'],samples=[a,(a+b)//2,b])
        notes.append('')
        rows.append(row)
    warnings=list(dict.fromkeys(warnings))
    items=[part for row in rows for part in row['actions']]
    stats=dict(compositions=sum(bool(row['stage']) for row in rows),
               action_shots=sum(bool(row['actions']) for row in rows),
               actions=len(items),types=dict(Counter(p['type'] for p in items)),
               timed=sum(bool(p['cue']) for p in items),
               bridges=sum(bool(r['bridge']) for r in rows))
    out=dict(preview=preview,fps=fps,summary=stats,shots=rows,warnings=warnings)
    if not preview:_pages(folder/'build/film.mp4',[r for r in rows if 'samples' in r],folder,fps)
    (folder/'orchestration.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (folder/'编排手记.txt').write_text('\n'.join(notes+warnings)+'\n',encoding='utf-8')
    print(f"画面编排    {stats['compositions']} 镜组合    {stats['timed']} 个动作跟字幕    {stats['bridges']} 处跟随")
    for w in warnings[:8]:print('编排提示',w)
    return stats
