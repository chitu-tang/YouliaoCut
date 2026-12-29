"""Choose cleared media for a narrated cut. The model never chooses a filesystem path."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import shutil
import unicodedata

import media_library as library
import media_render

TYPES = {*library.LABELS, 'auto', 'draw', 'component'}
FIELDS = {'query','look','zoom','prefer','must','avoid','required','focus','fit','motion','moment','in','cue','action','id','prompt'}
ACT = re.compile('抬爪|抬起爪|挥爪|转身|奔跑|走路|跳跃|跳起|飞奔|追逐|奔向|拥抱|摇头|打滚|摔倒|起飞|落水|游动|奔腾|握手|眨眼')
UI = re.compile('界面|屏幕|录屏|点击|按钮|鼠标|菜单|截图|网页操作')
LOGIC = re.compile('公式|推导|对比图|示意图|柱状|折线图|流程图|坐标轴|百分比|计算过程|数量关系|原理图')


def cue_frame(t,fps):
    # Match art.overlay exactly, including timestamps just above a frame boundary.
    n = round(t*fps)
    return n if n/fps >= t else n+1


def validate(scene):
    """Allow cue numbers and descriptions, never source names, paths or code."""
    value = scene.get('material', {})
    parts = value if isinstance(value, list) else [value]
    if not 1 <= len(parts) <= 6:
        raise ValueError('material 每镜可指定 1 到 6 个画面')
    last = 0
    for part in parts:
        if not isinstance(part, dict) or set(part)-FIELDS:
            raise ValueError('material 只接受画面需求，不能填写素材路径')
        for k,n in [('query',180),('action',48),('prompt',480)]:
            if k in part:
                library.phrase(part[k], n)
        for k in ('must','avoid'):
            library.terms(part.get(k, []))
        if 'focus' in part:
            library.position(part['focus'])
        if 'id' in part and not re.fullmatch(r'[a-f0-9]{12,64}',library.phrase(part['id'])):
            raise ValueError('素材 id 是内容校验值的前 12 至 64 位')
        if part.get('prefer','auto') not in TYPES or part.get('fit','cover') not in ('cover','contain'):
            raise ValueError('请检查素材 prefer 或 fit')
        if part.get('motion','still') not in ('still','push','pull') or type(part.get('required',False)) is not bool:
            raise ValueError('请检查素材 motion 或 required')
        if part.get('look','natural') not in ('natural','moonlight'):
            raise ValueError('look 可选 natural 或 moonlight')
        if part.get('moment','auto') not in ('auto','active','calm','impact','settle'):
            raise ValueError('moment 只支持 auto、active、calm、impact、settle')
        zoom = part.get('zoom',1)
        if type(zoom) not in (float,int) or not 1 <= zoom <= 2.5:
            raise ValueError('照片 zoom 为 1 到 2.5 倍')
        offset = part.get('in',0)
        if type(offset) not in (float,int) or not 0 <= offset <= 86400:
            raise ValueError('in 应为 0 至 86400 秒')
        cue = part.get('cue',1)
        if type(cue) is not int or cue <= last or (not last and cue != 1) or (cue > 1 and cue > len(scene.get('captions',[]))):
            raise ValueError('第一幅从字幕 1 开始，后续 cue 递增且不超过手切字幕数')
        last = cue
        if part.get('prefer') in ('draw','component') and (len(parts)>1 or part.get('required') or part.get('id')):
            raise ValueError('保留图解时请单独成镜，无须指定外部素材')
    return parts


def norm(s):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',s).casefold())


def intention(s, item):
    q = item.get('query') or s.get('visual',{}).get('query') or s['text']
    want = item.get('prefer','auto')
    why = '按指定类型选材'
    if s.get('role') == 'math' or s.get('kind') in ('stat','bars') or (want=='auto' and LOGIC.search(q)):
        want, why = 'component','保留数字、关系和推导的原始图解'
    elif want == 'auto':
        beat = s.get('beat',{}).get('kind')
        if UI.search(q):
            want, why = 'screen','操作步骤要看清真实界面'
        elif item.get('action') or ACT.search(q):
            want, why = 'footage','连续动作优先用实拍，避免扭动静态身体'
        elif beat in ('question','close','answer') or len(s['text']) / max(1,len(s.get('captions',[]))) > 15:
            want, why = 'photo','留出看细节和听旁白的时间'
        else:
            want, why = 'footage','优先展示环境或动作的真实变化'
    return q, want, why


def ranked(s, item, q, want, assets, used, previous, rejected=None, *, semantic=False):
    if want in ('draw','component'):
        return []
    must = [norm(t) for t in item.get('must',[])]
    avoid = [norm(t) for t in item.get('avoid',[])]
    request = norm(q)
    action = item.get('action')
    if not action and (match:=ACT.search(q)) and want in ('footage','ai_video'):
        action = match.group()
    # Keep explicit environment constraints separate from general topical relevance.
    outdoor = re.search('池塘|户外|野外|湖里|湖面|河里|溪流',q+s['text'])
    if outdoor:
        avoid += ['鱼缸','水族箱','室内']
    if re.search('夜色|夜晚|夜里|夜景',q+s['text']):
        avoid += ['白天','正午','日间']
    out = []
    for a in assets:
        kind = a['kind']
        if kind != want and (kind not in ('photo','footage') or want not in ('photo','footage')
                             or item.get('prefer','auto')!='auto'):
            continue
        if s.get('role')=='fact' and kind.startswith('ai_'):
            continue
        if item.get('id') and not a['sha256'].startswith(item['id']):
            continue
        start = item.get('in',a['start'])
        if (start and a['duration'] is None) or (a['duration'] is not None and a['duration']-start < .4):
            continue
        names = [norm(t) for t in [a['title'],*a['tags']]]
        def contains(t):
            return t and any(t in x for x in names)
        conflict = [t for t in dict.fromkeys(avoid) if contains(t)]
        if conflict and rejected is not None and any(t and t in request for t in names):
            rejected.append(dict(id=a['sha256'][:12],name=a['name'],reason='画面冲突，含有'+'、'.join(conflict)))
        if conflict or any(not contains(t) for t in must):
            continue
        if action and (kind not in ('ai_video','footage','screen') or not a['duration']
                                   or ((not semantic or item.get('action')) and norm(action) not in names)):
            if rejected is not None and (must or any(t and t in request for t in names)):
                rejected.append(dict(id=a['sha256'][:12],name=a['name'],reason='没有可核对的连续动作 '+action))
            continue
        hits = sorted({t for t in names if t and t in request and (len(t)>1 or t==request)})
        if not (semantic or must or hits or item.get('id')):
            continue
        if item.get('zoom',1)>1 and a['duration'] is not None:
            continue
        pts = (22 if kind==want else 4) + sum(min(8,len(t))*4 for t in hits)
        pts += min(12,int(a['height']/90)) - 7*len(a['warnings'])
        pts -= 15*used.count(a['sha256']) + 38*(previous == a['sha256'])
        out.append((pts,a,sorted(set(must+hits))))
    return sorted(out,key=lambda row:(-row[0],row[1]['sha256']))


def ticket(i, item, q, want):
    moving = want=='ai_video' or (want=='footage' and (item.get('action') or ACT.search(q)))
    kind = 'ai_video' if moving else 'ai_image'
    guide = ('连续单一动作，身体重量和关节运动自然，主体轮廓稳定，固定机位。'
             if moving else '原创叙事插画，单一清晰焦点，保持自然比例。')
    action = item.get('action') or (ACT.search(q).group() if moving and ACT.search(q) else '')
    tags = [*item.get('must',[]),*([action] if action else []),q[:48]]
    return dict(shot=i,cue=item.get('cue',1),kind=kind,tags=list(dict.fromkeys(tags))[:32],
                prompt=item.get('prompt') or f'横屏 16 比 9。{q}。{guide}下方留字幕空间，无文字和标志。')


def kind_can_tint(scene,a):
    return a['kind']!='screen' and scene.get('role')!='fact'


def clip_for(s,item,q,a):
    cue=item.get('cue',1)
    video = a['duration'] is not None
    fit = item.get('fit','contain' if a['width']<a['height'] else 'cover')
    if a['kind']=='screen':
        fit = 'contain'
    tone = s.get('beat',{}).get('kind')
    motion = item.get('motion','push' if tone in ('hook','show') else 'pull' if tone=='close' else 'still')
    if fit=='contain' or video:
        motion='still'
    look = item.get('look','natural') if kind_can_tint(s,a) else 'natural'
    pick = dict(a,cue=cue,query=q,look=look,zoom=item.get('zoom',1) if fit=='cover' else 1,start=item.get('in',a['start']),focus=item.get('focus',a['focus']),
                fit=fit,motion=motion,file='assets/'+a['sha256']+Path(a['name']).suffix.lower())
    return pick


def compose(data, folder=None, own=False, *, selector=None):
    """Plan the full edit before any TTS. Each narration keeps a complete offline alternative."""
    assets,rejected = library.scan(folder,own)
    if selector is not None:
        selector.index(folder,assets,data)
        rejected.extend(selector.issues)
    rows,used,tasks,missing = [],[],[],[]
    inspections = {}
    repairs = []
    d = deepcopy(data)
    for i,s in enumerate(d['scenes'],1):
        pieces = validate(s)
        picks,details = [],[]
        for item in pieces:
            q,want,why = intention(s,item)
            cue = item.get('cue',1)
            prev = picks[-1]['sha256'] if picks else (used[-1] if used else None)
            rejected_parts = []
            pool = ranked(s,item,q,want,assets,used,prev,rejected_parts,semantic=selector is not None)
            if selector is not None and pool:
                pool = selector.preflight(i,s,item,q,want,pool,prev)
            # Inspect at each actual requested offset, including later uses of the same clip.
            while pool:
                score,candidate,hits = pool[0]
                start = item.get('in',candidate['start'])
                key = (candidate['sha256'],start)
                try:
                    if key not in inspections:
                        inspections[key] = candidate if selector is None and start==candidate['start'] else dict(candidate,
                            **media_render.inspect_asset(Path(folder)/candidate['name'],candidate['kind'],start))
                    checked = inspections[key]
                    if any('接近纯色' in w for w in checked['warnings']):
                        raise ValueError('起点接近纯色')
                    pool[0] = score,checked,hits
                    break
                except ValueError as exc:
                    pool.pop(0)
                    repairs.append(dict(shot=i,cue=cue,discard=candidate['name'],reason=str(exc),
                                        change='改选下一候选' if pool else '回到原分镜'))
            detail = dict(cue=cue,query=q,want=want,reason=why,conflicts=rejected_parts[:6],
                          candidates=[dict(id=a['sha256'][:12],score=k,title=a['title'],hits=t)
                                      for k,a,t in pool[:3]])
            details.append(detail)
            if not pool:
                if want not in ('draw','component'):
                    detail['reason'] += '。缺少符合条件且已核权的素材'
                    if s.get('role')!='fact' and want!='screen':
                        tasks.append(ticket(i,item,q,want))
                if item.get('required') or item.get('id'):
                    missing.append(f'第 {i} 镜字幕 {cue}「{q}」')
                continue
            _,a,_ = pool[0]
            pick=clip_for(s,item,q,deepcopy(a))
            picks.append(pick)
        if len(picks) != len(pieces):
            if any(x.get('required') or x.get('id') for x in pieces) and not missing:
                missing.append(f'第 {i} 镜的配套画面')
            picks = []
        if picks:
            used.extend(a['sha256'] for a in picks)
            s['_media'] = picks
        else:
            used.append('')
        rows.append(dict(shot=i,parts=details,selected=[x['sha256'][:12] for x in picks]))
    return d,dict(shots=rows,repairs=repairs,rejected=rejected,approved=len(assets),tasks=tasks,missing=missing)


def explain(report):
    print(f"素材预检    {report['approved']} 件可选    {len(report['rejected'])} 件未采用")
    for r in report['rejected'][:12]:
        print('跳过',r['name'],r['reason'])
    for r in report['repairs']:
        print('已调整',r['discard'],r['reason'],r['change'])
    for row in report['shots']:
        for part in row['parts']:
            for reject in part['conflicts'][:2]:
                print(f"{row['shot']:02}  排除",reject['name'],reject['reason'])
        picks = ' → '.join(p['candidates'][0]['title'] for p in row['parts']) if row['selected'] else '保留分镜原画面'
        print(f"{row['shot']:02}  {picks}    "+' / '.join(p['reason'] for p in row['parts']))
    if report['missing']:
        raise ValueError('必需素材未配齐，配音前停止。'+'、'.join(report['missing']))


def stage(data,root,out):
    for s in data['scenes']:
        for clip in s.get('_media',[]):
            src = Path(root)/clip['name']
            target = out/clip['file']
            target.parent.mkdir(exist_ok=True)
            if target.exists():
                continue
            if src.is_symlink() or not src.is_file():
                raise ValueError('原素材已变更')
            shutil.copyfile(src,target)
            if library.digest(target)!=clip['sha256']:
                raise ValueError('素材校验失败，请重新审阅')



def activate(scenes, base, *, pending=False):
    """Only use bundled copies. Recheck on direct re-edits of selected.json, too."""
    for i,s in enumerate(scenes):
        clips = s.pop('_media',None)
        if not clips:
            continue
        for c in clips:
            file = base/c['file']
            ext = file.suffix.lower()
            if (not re.fullmatch('[a-f0-9]{64}',c['sha256']) or ext not in media_render.IMAGES|media_render.VIDEOS
                or c['file']!='assets/'+c['sha256']+ext or file.is_symlink() or file.parent.is_symlink()
                or (not pending and (not file.is_file() or library.digest(file)!=c['sha256']))):
                raise ValueError('素材副本缺失或有变化')
        s.update(kind='material', clips=clips, reason='使用已核对的本地素材')
        for k in ('_pairs','bridge','draw'):
            s.pop(k,None)
        if i+1<len(scenes):
            scenes[i+1].pop('_pairs',None)


def sync(scene,tm,cues,fps):
    """Cut at the actual caption onset, never at an estimated word count."""
    clips = scene['clips']
    first = tm['start_frame']
    starts = [first]+[cue_frame(cues[c['cue']-1]['start'],fps) for c in clips[1:]]
    for c,a,b in zip(clips,starts,starts[1:]+[tm['end_frame']]):
        if b<=a:
            raise ValueError('镜内切点重叠，请减少素材或调整字幕')
        c.update(first=a,last=b)
        if c.get('scan_end') is not None and c['start']+(b-a)/fps>c['scan_end']+1e-5:
            raise ValueError('返修会超出选定的连续素材范围')
        if b-a < fps*.55:
            c['warnings'].append('停留不足 0.55 秒，请看切点')
        if c['duration'] is not None:
            hold = (b-a)/fps - (c['duration']-c['start'])
            if hold>1/fps:
                c['warnings'].append(f'素材偏短，末帧延长 {hold:.2f} 秒，不循环动作')
    if len(clips)>1:
        scene['transition_frames'] = min(scene['transition_frames'],(starts[1]-first)//2)


# Opt-in night grade for fiction. Leave screen captures and evidence untouched.
MOONLIGHT = [round(lift+gain*255*(v/255)**1.23)
             for lift,gain in ((4,.66),(12,.80),(27,.89)) for v in range(256)]


def sequence(scene,base,fps,offset=0):
    for clip in scene['clips']:
        n = clip['last']-clip['first']
        if offset >= n:
            offset -= n
            continue
        source = media_render.frames(base/clip['file'],clip['kind'],n,fps,start=clip['start'],
                                       fit=clip['fit'],focus=clip['focus'],motion=clip['motion'],offset=offset,zoom=clip.get('zoom',1))
        if clip.get('look')=='moonlight':
            for im in source:
                yield im.point(MOONLIGHT)
        else:
            yield from source
        offset=0
