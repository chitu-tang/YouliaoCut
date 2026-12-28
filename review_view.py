"""Private review desk and evidence from the encoded originals, never a simulated before."""
from __future__ import annotations
import json
import math
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw
import art
import transitions

LABELS={'fixed':'复检消除','open':'留待复核','reverted':'已撤回'}
AREAS={'sound':'声音与字幕','motion':'动作','visual':'画面','pixels':'解码帧'}


def sample(row,fps):
    if row['code']=='cue_pause':
        return math.floor((row['from_s']+row['to_s'])*fps/2)
    return row['frame']


def evidence(folder, items, fps):
    # Include both unresolved and repaired findings. Limit only the contact sheets.
    rows=sorted(items,key=lambda r:(r['shot'],r['frame']))
    for row in rows:
        row['evidence_frame']=sample(row,fps)
    for start in range(0,min(48,len(rows)),24):
        group=rows[start:start+24]
        indices=sorted({x['evidence_frame'] for x in group})
        a=transitions._decode(folder/'review'/'initial.mp4',indices)
        b=transitions._decode(folder/'build'/'film.mp4',indices)
        for j in range(0,len(group),4):
            subset=group[j:j+4]
            screen=Image.new('RGB',(1024,75+len(subset)*396),'#F7F5EE')
            draw=ImageDraw.Draw(screen)
            ink='#122F39'
            art.say(draw,(23,36),'初版    /    同一帧',29,ink,458,'lm')
            art.say(draw,(524,36),'交付版    /    正片抽帧',29,'#006E61',458,'lm')
            for i,row in enumerate(subset):
                t=row['evidence_frame']
                y=70+i*396
                screen.paste(a[t],(22,y))
                screen.paste(b[t],(522,y))
                img=ImageChops.difference(a[t],b[t])
                rgb=img.split()
                mask=ImageChops.lighter(ImageChops.lighter(*rgb[:2]),rgb[2])
                row['changed_pixels_480']=sum(mask.histogram()[13:])
                desc=f"第 {row['shot']} 镜     {t/fps:.2f} 秒     #{t}     "+LABELS[row['status']]
                art.say(draw,(24,y+293),desc,23,'#006E61',963,'lm')
                art.say(draw,(24,y+329),row['message'],24,ink,965,'lm')
                body=row['fix'] if row['status']=='fixed' else row['after_message']
                art.say(draw,(24,y+362),body,22,'#526773',965,'lm')
            page=1+(start+j)//4
            screen.save(folder/'review'/f'对照-{page:02}.jpg',quality=95,subsampling=0)


def write(folder,report,info,final):
    summary=report['summary']
    items=report['issues']
    evidence(folder,items,info['fps'])
    note=(f"初版检出 {summary['found']} 项，复检消除 {summary['fixed']} 项，"
          f"仍需核看 {summary['open']} 项，其中撤回 {summary['reverted']} 项。")
    if summary['mode']=='report':note=f"本次只检查，初版检出 {len(items)} 项，保留初版。"
    note+=f" 已解码 {info['frames']} 帧。"

    lines=['本地审片记录',note,'镜号从 1 起，帧号从 0 起。用浏览器打开同目录的「审片台.html」。',
           '同一镜头中多个图层分别统计。图层编号从 1 起。本页依据实际帧、图层、配音停顿和时间线规则。无法判断事实、读音或动画是否符合原意。']
    for row in items:
        f=row['evidence_frame']
        state=LABELS[row['status']]
        lines.extend(['',f"第 {row['shot']} 镜    {f/info['fps']:.2f} 秒    第 {f} 帧    {state}",
                      row['message']])
        if row['fix']:lines.append(('已调整' if state=='复检消除' else '建议方案')+'    '+row['fix'])
        lines.append('复核    '+row['after_message'])
    for trial in report['attempts']:
        if 'reason' in trial:lines.append(f"第 {trial['number']} 轮    "+trial['reason'])
    lines+=['','复核范围    初版及候选均检查音视频解码、时长、字幕切点和动作窗口。'
            '图内文字检查采用多帧抽样，不涵盖任意外部素材。',
            '返修单保存在 review.json。对照图最多展示前 48 个问题，缩略图差异不能单独证明已经修好。']
    (folder/'审片记录.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    desk=Path(__file__).with_name('review_desk.html').read_text(encoding='utf-8')
    rows=[dict(shot=r['shot'],what=r['message'],status=r['status'],label=LABELS[r['status']],
               fix=r['fix'],frame=r['evidence_frame'],area=AREAS[r['domain']]) for r in items]
    data=dict(rows=rows,summary=note,title=final['title'],fps=final['fps'])
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c')
    (folder/'审片台.html').write_text(desk.replace('__REVIEW_DATA__',payload),encoding='utf-8')
