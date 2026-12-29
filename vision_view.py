"""Offline evidence for shot selection. Only trusted, project-relative media URLs."""
from __future__ import annotations

from collections import Counter
from html import escape
import json
import math
from pathlib import Path
import re
from string import Template

from media_library import LABELS

MOMENTS = {'auto':'连贯画面', 'calm':'平稳停留', 'still':'静态画面',
           'active':'动作明显', 'impact':'动作切入', 'settle':'逐渐平息'}


def _e(value):
    return escape(str(value))


def _n(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError('选镜记录中的数值异常')
    return value


def _thumb(folder, item):
    path = item.get('thumb')
    if (not isinstance(path, str) or not re.fullmatch(
            r'vision/[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,140}\.(?:jpg|jpeg|png|webp)', path)):
        return ''
    file = folder/path
    if file.parent.is_symlink() or file.is_symlink() or not file.is_file():
        return ''
    return f'<img alt="素材缩略图" loading="lazy" src="{path}">'


def _time(first, last):
    return f'{_n(first):.2f} – {_n(last):.2f} 秒'


def _uncertain(d):
    return bool(d.get('uncertain') or any('区分度较低' in str(t) for t in d['reasons']))


def _timeline(w, asset):
    """Draw just the analyzed interval, even if a long file was only partly scanned."""
    if w.get('out') is None:
        return '<p class="source">静态画面，无需选择原片入点</p>'
    lo,hi = _n(asset['start']), _n(asset['end'])
    if hi <= lo:
        return ''
    def pos(t):
        return min(100.,max(0.,100*(_n(t)-lo)/(hi-lo)))
    left,right = pos(w['start']),pos(w['out'])
    name = '取用 '+_time(w['start'],w['out'])
    peak = '没有明显运动峰值'
    marks = []
    for seg in asset['segments'][1:]:
        marks.append(f'<i class="boundary" style="left:{pos(seg["start"]):.4f}%"></i>')
    marks.append(f'<i class="band" style="left:{left:.4f}%;width:{max(0,right-left):.4f}%"></i>')
    if w.get('peak') is not None:
        marks.append(f'<i class="peak" style="left:{pos(w["peak"]):.4f}%"></i>')
        peak = f'运动峰值 {_n(w["peak"]):.3f} 秒'
    return f'''<div class="timeline"><div class="between">
    <b>{name}</b><span class="amber">{peak}</span></div>
    <div class="track" role="img" aria-label="原片{_time(lo,hi)}，{name}，{peak}">{''.join(marks)}</div>
    <div class="between small"><span>{lo:.2f} 秒</span>
    <span>原片{'扫描范围' if asset.get('truncated') else '时间'} · 第 {int(w['segment'])} 段</span>
    <span>{hi:.2f} 秒</span></div></div>'''


def _option(folder, option, index, assets, numbers):
    idx = numbers[option['id']]
    source = assets[option['id']]
    thumb = _thumb(folder,option) or _thumb(folder,source)
    role = '采用' if index == 0 else f'备选 {index}'
    when = '静态画面' if option['out'] is None else _time(option['start'],option['out'])
    return f'''<button class="choice {'chosen' if not index else ''}" data-source="{idx}">
    {thumb}<span class="between"><b>{role}</b><strong>{_n(option['points']):.2f} 分</strong></span>
    <span>{_e(option['name'])}</span><small>{when}</small>
    <small>图文相似度 {_n(option['mean']):.3f}</small>
    <small>画质 {_n(option['quality']):.2f}　运动 {_n(option['activity']):.2f}</small></button>'''


def _card(folder, d, scene, j, fps, assets, numbers, preview):
    w = d['chosen']
    asset = assets[w['id']]
    i, cue = int(d['shot']),int(d['cue'])
    index = numbers[w['id']]
    start,end = _n(d['first'])/fps,_n(d['last'])/fps
    times = _time(start,end)
    at = (f'<span>{times}</span>' if preview else
          f'<button class="play" data-play="{start:.8f}">▶ {times}</button>')
    spoken = '，'.join(c['text'] for c in scene.get('cues',[])[cue-1:] if c['start'] < end-1/fps+1e-7)
    gallery = ''.join(f'<img loading="lazy" alt="第 {i} 镜第 {j} 段{label}" '
                      f'src="frames/{i:02}-{j}-{k}.jpg">'
                      for k,label in enumerate(('前段','中段','后段'),1))
    low = _uncertain(d)
    mark = '<span class="flag">建议复看</span>' if low else ''
    reasons = '。'.join(_e(x) for x in d['reasons'])
    opts = ''.join(_option(folder,opt,n,assets,numbers) for n,opt in enumerate(d['options']))
    count = len(d['options'])
    summary = '只找到一个可用候选' if count == 1 else f'比较前 {count} 个候选'
    rejected = '、'.join(_e(x) for x in d.get('excluded',d.get('rejected_short',[])))
    if rejected:
        rejected = f'<p>未入围素材（画质、时长、动作或图文相关度不足）　{rejected}</p>'
    moment = MOMENTS.get(w['moment'],'画面匹配')
    kind = LABELS.get(asset['kind'],'素材')
    return f'''<article class="decision" data-low="{int(low)}" data-from="{start:.8f}" data-to="{end:.8f}">
    <header class="between"><div class="row">
    <b>{i:02}.{j}　{kind}</b><span>字幕 {cue} 起</span>{mark}</div>{at}</header>
    <h2>{_e(spoken or scene.get('text') or d['query'])}</h2>
    <div class="gallery">{gallery}</div>
    <p class="sub">画面需求　{_e(d['query'])}</p>
    <div class="between"><button class="link" data-source="{index}">{_e(w['name'])} ↗</button>
    <span>图文相似度 <b>{_n(w['mean']):.3f}</b></span></div>
    {_timeline(w,asset)}
    <p class="reason"><b>{moment}</b>　{reasons}。</p>
    <details{' open' if low else ''}><summary>{summary}</summary>
    <div class="choices">{opts}</div>
    <small>点击候选查看整件素材。综合分计入图文匹配、画质、动静和重复使用情况。</small>
    {rejected}</details></article>'''


def _inventory(folder, asset, idx, count, fallback):
    related = ''.join(f'<li><span>{_e(x["query"])}</span><b>{_n(x["similarity"]):.3f}</b></li>'
                      for x in asset['related'][:3])
    thumb = _thumb(folder,asset) or _thumb(folder,fallback)
    used = f'入选 {count} 次' if count else '未入选'
    label = LABELS.get(asset['kind'],'素材')
    low,high = asset['start'],asset['end']
    extent = _time(low,high) if high > low else '单张图片'
    truncated = '　仅分析了部分原片' if asset.get('truncated') else ''
    sections = ''
    if high > low:
        def segment(n,seg):
            level = _n(seg['moment'])
            peak = f'运动峰值 {_n(seg["peak"]):.3f} 秒' if level>.005 else '无明显运动'
            return f'<li><span>{n:02}　{_time(seg["start"],seg["end"])}</span><span>{peak}</span></li>'
        timeline = ''.join(segment(i,s) for i,s in enumerate(asset['segments'],1))
        sections = f'''<details><summary>检测到 {len(asset['segments'])} 段连续画面</summary>
            <ol>{timeline}</ol></details>'''
    return f'''<article id="source-{idx}" tabindex="-1">
    <div class="between"><b>{label}　{extent}</b><span>{used}</span></div>
    <h2>{_e(asset['name'])}</h2><div class="asset">{thumb}<div>
    <small>最接近的画面需求 · 整件平均相似度</small><ol>{related}</ol></div></div>
    <p>共取 {int(asset['sampled'])} 帧，送入本地图文模型 {int(asset['encoded'])} 帧{truncated}</p>
    {sections}</article>'''


def write(folder, report, info, preview):
    folder = Path(folder)
    vision = report['vision']
    inventory, decisions = vision['inventory'],vision['decisions']
    issues = vision.get('issues',[])
    summary = dict(assets=len(inventory),sampled=sum(x['sampled'] for x in inventory),
                   encoded=sum(x['encoded'] for x in inventory),decisions=len(decisions),
                   uncertain=sum(_uncertain(x) for x in decisions),issues=len(issues))
    assets = {a['id']:a for a in inventory}
    numbers = {a['id']:i for i,a in enumerate(inventory,1)}
    by_shot = Counter()
    uses = Counter()
    thumbnails = {}
    body = []
    for reason in vision.get('fallbacks',{}).values():
        body.append(f'<article><b>整镜保留原分镜</b><p>{_e(reason)}</p></article>')
    for d in decisions:
        shot = int(d['shot'])
        # An accepted review may move a subtitle and therefore its cut.
        clip=next((c for c in info['scenes'][shot-1].get('clips',[]) if c['cue']==d['cue']),None)
        if clip and (d['first'],d['last'])!=(clip['first'],clip['last']):
            d.update(first=clip['first'],last=clip['last'],seconds=round((clip['last']-clip['first'])/info['fps'],5))
            w=d['chosen']
            if w['out'] is not None:
                w['out']=round(w['start']+d['seconds'],5)
            d['reasons'].append('审片后跟随实录停顿微调切点，评分保留初选值')
        by_shot[shot] += 1
        uses[d['chosen']['id']] += 1
        for option in d['options']:
            if option.get('thumb'):
                thumbnails.setdefault(option['id'],option)
        body.append(_card(folder,d,info['scenes'][shot-1],by_shot[shot],
                          _n(info['fps']),assets,numbers,preview))
    sources = [_inventory(folder,a,n,uses[a['id']],thumbnails.get(a['id'],{}))
               for n,a in enumerate(inventory,1)]
    if issues:
        alerts = ''.join(f"<li>{_e(x['name'])}　{_e(x['reason'])}</li>" for x in issues)
        sources.insert(0, f'<article><b class="amber">跳过的素材</b><ul>{alerts}</ul></article>')
    player = ('<p class="reason">分镜预览 · 取样不含完整转场。正式导出后可按时间播放。</p>'
              if preview else '<video controls playsinline preload="metadata" src="build/film.mp4"></video>')
    template = Template(Path(__file__).with_name('vision_desk.html').read_text(encoding='utf-8'))
    page = template.substitute(title=_e(info['title']), model=_e(vision['model']), player=player,
                               cards=''.join(body) or '<p>本期没有入选的外部画面。请查看素材导演台。</p>',
                               sources=''.join(sources) or '<p>本期没有需要识别的素材。</p>',
                               **summary)
    (folder/'vision.json').write_text(json.dumps(vision,ensure_ascii=False,indent=2,allow_nan=False)+'\n',
                                      encoding='utf-8')
    (folder/'选镜台.html').write_text(page,encoding='utf-8')
    print(f"选镜台    {summary['assets']} 件素材    {summary['decisions']} 个入选画面    建议复看 {summary['uncertain']} 处")
    return summary
