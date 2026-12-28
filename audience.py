"""Summarise only explicitly supplied, opt-in feedback for one delivered film."""
from __future__ import annotations

import json
import math
from pathlib import Path

import cut


def read(path, digest, duration):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>16384:
        raise ValueError('请选择试看片导出的普通小文件')
    item=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(item,dict) or item.keys()!={'version','film','opening','seconds','reason','finished'}:
        raise ValueError('反馈字段不完整或有额外字段')
    if type(item['version']) is not int or item['version']!=1 or item['film']!=digest:
        raise ValueError('反馈来自不同影片或不支持的版本')
    choice,stop,done,why=(item[k] for k in ('opening','seconds','finished','reason'))
    if (choice not in ('continue','leave','clear') or type(done) is not bool
            or type(stop) not in (int,float) or not 0<=stop<=duration+.08 or not math.isfinite(stop)
            or not isinstance(why,str) or len(why)>160):
        raise ValueError('反馈中的选项、时间或原因无效')
    boundary=min(3,max(duration/2,duration-.25))
    if ((done and (choice!='continue' or abs(duration-stop)>.08))
            or (choice!='leave' and stop<boundary-.08)
            or (choice!='continue' and stop>boundary+.08)):
        raise ValueError('试看时间与所选意向冲突')
    return choice,stop,done,' '.join(''.join(c if c.isprintable() else ' ' for c in why).split())


def summary(folder, paths):
    folder=Path(folder)
    pace=json.loads((folder/'pace.json').read_text(encoding='utf-8'))
    if pace.get('preview') or not pace.get('shots'):
        raise ValueError('请选择已启用导演台并且正式出片的工程')
    digest=cut.digest(folder/'build/film.mp4')
    if digest!=pace.get('film_sha256'):
        raise ValueError('影片与导演记录不匹配，请用交付时的原工程')
    seen=set()
    totals=dict(leave=0,clear=0,continued=0,finished=0)
    comments=[]
    stops={}
    for n,p in enumerate(map(Path,paths),1):
        if p.resolve() in seen:raise ValueError('同一份反馈只能计算一次')
        seen.add(p.resolve())
        choice,stop,done,why=read(p,digest,pace['seconds'])
        totals['continued' if choice=='continue' else choice]+=1
        totals['finished']+=int(done)
        shot=next((s for s in pace['shots'] if stop<s['end']),pace['shots'][-1])
        status='看完' if done else '已懂' if choice=='clear' else '中途停下' if choice=='continue' else '开场停下'
        if not done and choice!='clear':
            stops[shot['shot']]=stops.get(shot['shot'],0)+1
        comments.append(f"记录 {n}    {status}    {stop:.3f} 秒    第 {shot['shot']} 镜"+('    留言「'+why+'」' if why else ''))
    result=[f"《{pace['title']}》    本地自愿反馈 {len(seen)} 份",
            "开场选继续 {continued} 份，停下 {leave} 份，已经懂了 {clear} 份。其中播放到结尾 {finished} 份。".format(**totals)]
    for s in pace['shots']:
        if s['shot'] in stops:
            result.append(f"第 {s['shot']} 镜    {stops[s['shot']]} 份停下    复看 {s['start']:.2f} 至 {s['end']:.2f} 秒    {s['focus']}")
    return '\n'.join(result+['按反馈文件计数，无法识别重复参与。已懂单列。停下的位置不能证明原因。留言只作参考。']+comments)
