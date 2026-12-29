"""Local semantic retrieval followed by a second pass against measured speech.

No metadata is embedded as if it described pixels. The caller always enforces
rights, explicit user constraints and media types before choosing a source.
"""
from __future__ import annotations

from bisect import bisect_left
from copy import deepcopy
import io
from pathlib import Path
import re

import numpy as np

import shot_scan
import media_render
import mix

# A small set of unrelated captions gives a baseline for an image that scores
# unusually highly on many texts. These are comparison terms, not detections.
BASE = ('城市街道','室内房间','自然风景','人物肖像','几何图形','黑色背景',
        '手持物品','动物特写','远处的建筑','生活用品','电脑屏幕','交通工具')
MOMENTS = {'auto','active','calm','settle','impact'}


def intention(s, part, q):
    requested=part.get('moment','auto')
    if requested!='auto':
        return requested
    beat=s.get('beat',{})
    if beat.get('sound') in ('drop','snap','tap') and beat.get('cue')==part.get('cue',1):
        return 'impact'
    if re.search('渐平|静下来|消散|平息|停下',q):
        return 'settle'
    if part.get('action') or mix.ACT.search(q) or beat.get('kind') in ('hook','turn'):
        return 'active'
    return 'calm' if beat.get('kind') in ('question','answer','close') else 'auto'


def _r(x):
    return round(float(x),5)


def _pick_indices(scan):
    """At most two regular embeddings per second plus scene ends and peaks."""
    frames=scan['frames']
    if not scan['duration']:
        return [0]
    def index(t):
        return max(0,min(len(frames)-1,round((t-scan['start'])*scan['rate'])))
    picks=set(range(0,len(frames),max(1,scan['rate']//2)))
    for seg in scan['segments']:
        picks.update((index(seg['start']),index(seg['peak']),index(seg['end']-1/scan['rate'])))
    return sorted(picks)


def _window(scan, scores, seconds, moment, used, fixed=None, *, require_motion=False, reference=None):
    """Search one scene at a time. Out is exclusive. Never loop across a cut."""
    frames=scan['frames']
    if scan['duration'] is None:
        f=frames[0]
        if f['quality']<=0 or require_motion:
            return None
        return dict(start=0.,out=None,peak=None,mean=_r(scores[0]),quality=f['quality'],
                    activity=0.,rank=_r(100*scores[0]+2*f['quality']),segment=1,overlap=0.,
                    focus=f['focus'],moment='still',segment_start=0.,segment_end=None)
    times=[f['time'] for f in frames]
    best=None
    for k,seg in enumerate(scan['segments'],1):
        lo,hi=seg['start'],seg['end']
        if fixed is not None and not lo<=fixed<hi:
            continue
        start=fixed if fixed is not None else lo
        if hi-start+1e-7<seconds:
            continue
        a=bisect_left(times,start)
        stops=[fixed] if fixed is not None else times[a:bisect_left(times,hi-seconds+1e-7)]
        for t in stops:
            stop=t+seconds
            i=bisect_left(times,t)
            j=bisect_left(times,stop-1e-7)
            block=frames[i:j]
            if not block or any(f['quality']<=0 or f['flash'] for f in block):
                continue
            motion=[f['motion'] for f in block]
            peak=max(range(len(block)),key=lambda z:motion[z]*block[z]['quality'])
            quality=sum(f['quality'] for f in block)/len(block)
            activity=sum(motion)/len(block)
            span=max(1,len(block)//3)
            if moment=='impact':
                # Align an action near the beginning of the spoken phrase.
                accent=max(range(min(len(block),max(1,round(.4*scan['rate'])))),
                           key=lambda z:motion[z]*block[z]['quality'])
                peak=accent
                action=14*motion[accent]+2*activity
            elif moment=='active':
                action=7*activity+3*motion[peak]
            elif moment=='settle':
                action=6*(sum(motion[:span])-sum(motion[-span:]))/span-3*motion[-1]
            elif moment=='calm':
                action=-4*activity
            else:
                action=1.5*activity
            sim=scores[i:j]
            mean=float(np.mean(sim))
            if require_motion and motion[peak]<=.005:
                continue
            if reference is not None and mean-float(np.mean(reference[i:j]))<.025:
                continue
            repeated=min(1.,sum(max(0.,min(stop,y)-max(t,x)) for x,y in used)/seconds)
            merit=100*(.75*mean+.25*min(sim))+2*quality+action-16*repeated
            # Prefer up to 250 ms of safe handles for a later subtitle repair.
            # Only compare with a tighter window when no roomier one exists.
            handle=(fixed is None and hi-stop>=.25-1e-7
                    and not any(f['flash'] or f['quality']<=0 for f in frames[j:bisect_left(times,stop+.25)]))
            if best is None or merit+2*handle>best['rank']+2*best['handle']+1e-6:
                best=dict(start=_r(t),out=_r(stop),peak=_r(block[peak]['time']) if motion[peak]>.005 else None,
                          quality=_r(quality),activity=_r(activity),mean=_r(mean),rank=_r(merit),handle=handle,action_score=_r(action),
                          overlap=_r(repeated),segment=k,segment_start=_r(lo),segment_end=_r(hi),
                          moment=moment,focus=block[peak]['focus'])
    return best


class Director:
    def __init__(self,model=None):
        if model is None:
            from vision_model import Vision
            model=Vision()
        self.model=model
        self.analysis={}
        self.decisions={}
        self.alternatives={}
        self.history={}
        self.assets=[]
        self.inventory=[]
        self.issues=[]
        self.thumbs={}
        self.fallbacks={}
        self.original=[]
        self.crops={}

    def reframe(self,key,col,zoom):
        # Compare the actual 16:9 crops, without stretching individual objects.
        from PIL import Image
        ident=(key,col,zoom)
        if ident not in self.crops:
            with Image.open(io.BytesIO(next(iter(self.thumbs[key[:12]].values())))) as im:
                points=[[x,y] for x in (.5,.33,.67) for y in (.5,.43,.75)]
                crops=[im.crop(media_render._box(*im.size,xy,zoom=zoom)) for xy in points]
                values=self.model.images(crops) @ self.texts[col]
                best=int(np.argmax(values))
                self.crops[ident]=(points[best],_r(values[best]))
        return self.crops[ident]

    def index(self,root,assets,data):
        import mix
        self.root=Path(root)
        self.assets=assets
        if len(assets)>60:
            raise ValueError('请把本次智能选镜目录精简至 60 件以内。')
        queries=[]
        for s in data['scenes']:
            for part in mix.validate(s):
                q,want,_=mix.intention(s,part)
                if want not in ('draw','component'):
                    queries.append(q)
        self.queries=list(dict.fromkeys(queries))
        if not self.queries or not assets:
            return
        prompts=self.queries+list(BASE)
        self.texts=np.asarray(self.model.texts(prompts))
        for idx,a in enumerate(assets,1):
            print(f"读画面 {idx}/{len(assets)}   {a['name']}",flush=True)
            try:
                scan=shot_scan.scan(self.root/a['name'],a['kind'],duration=a['duration'],start=a['start'])
            except (ValueError,OSError) as exc:
                self.issues.append(dict(name=a['name'],reason=str(exc)))
                continue
            frames=scan['frames']
            ids=_pick_indices(scan)
            pixels=[frames[k]['image'] for k in ids]
            features=np.asarray(self.model.images(pixels))
            # Keep bounded JPEG evidence in memory only until this episode is written.
            for n,pic in zip(ids,pixels):
                with io.BytesIO() as buf:
                    pic.save(buf,format='JPEG',quality=83)
                    self.thumbs.setdefault(a['sha256'][:12],{})[frames[n]['time']]=buf.getvalue()
            del pixels
            for f in frames:
                f.pop('image',None)
            sims=features @ self.texts.T
            if not np.isfinite(sims).all():
                raise ValueError('图文模型返回无效数值')
            cols=len(self.queries)
            times=np.array([f['time'] for f in frames])
            # Interpolate only within a detected scene.
            values=np.zeros((len(frames),cols))
            ref=np.zeros(len(frames))
            for seg in scan['segments']:
                ix=[j for j,n in enumerate(ids) if seg['start']<=times[n]<seg['end'] or not a['duration']]
                if not ix:
                    continue
                anchors=times[[ids[j] for j in ix]]
                span=(times>=seg['start']) & (times<seg['end']) if a['duration'] else np.ones(len(times),bool)
                for col in range(cols):
                    values[span,col]=np.interp(times[span],anchors,sims[ix,col])
                ref[span]=np.interp(times[span],anchors,np.median(sims[ix,cols:],axis=1))
            self.analysis[a['sha256']]=(scan,values,ref)
            prompts_by_score=sorted(zip(self.queries,np.mean(sims[:,:cols],axis=0)),key=lambda p:-p[1])
            self.inventory.append(dict(name=a['name'],id=a['sha256'][:12],kind=a['kind'],
                 rate=scan['rate'],start=scan['start'],end=scan['end'],truncated=scan['truncated'],
                 sampled=len(frames),encoded=len(ids),segments=scan['segments'],
                 related=[dict(query=q,similarity=_r(v)) for q,v in prompts_by_score[:3]]))

    def compare(self,pool,s,part,q,want,seconds,prior):
        col=self.queries.index(q)
        moment=intention(s,part,q)
        ranking=[]
        for tagscore,a,hits in pool:
            key=a['sha256']
            if key not in self.analysis:
                continue
            scan,values,ref=self.analysis[key]
            scores=values[:,col]
            fit=_window(scan,scores,seconds,moment,self.history.get(key,[]),part.get('in'),
                        require_motion=bool(part.get('action') or mix.ACT.search(q)),
                        reference=None if part.get('id') else ref)
            if not fit:
                continue
            if fit['out'] is None:
                relative=fit['mean']-float(ref[0])
            else:
                times=[f['time'] for f in scan['frames']]
                ii=bisect_left(times,fit['start'])
                jj=bisect_left(times,fit['out']-1e-7)
                relative=fit['mean']-float(np.mean(ref[ii:jj]))
            # Reject a weak generic match rather than filling an empty brief with an arbitrary clip.
            if relative < .025 and not part.get('id'):
                continue
            # Bound non-visual bonuses. Filenames never become image embeddings.
            # Motion can determine the best time within one source. Do not let
            # a busy but unrelated source outrank a clearer semantic match.
            points=fit['rank']+25*relative
            points-=max(0.,fit.get('action_score',0)-3.)
            # Prefer fresh frames of the right subject before switching subject.
            points+=max(0.,16*fit['overlap']-3.)
            if (fit['out'] is None and part.get('zoom',1)>1 and 'focus' not in part
                and part.get('fit','contain' if a['width']<a['height'] else 'cover')=='cover'):
                fit['focus'],fit['crop_score']=self.reframe(key,col,part['zoom'])
                points+=65*(fit['crop_score']-fit['mean'])
            points+=min(2.,.65*len(hits))+(1.25 if want==a['kind'] else 0)
            if prior==key and part.get('zoom',1)==1:
                points-=1.3
            if key in self.history and a['duration'] is None and part.get('zoom',1)==1:
                points-=2.0
            if a['width']<960:
                points-=2.5
            fit.update(relative=_r(relative),points=_r(points),name=a['name'],id=key[:12])
            ranking.append((points,a,hits,fit))
        ranking.sort(key=lambda r:(-r[0],r[1]['sha256']))
        return ranking

    def preflight(self,i,s,part,q,want,pool,prev):
        key=(i,part.get('cue',1))
        self.alternatives[key]=(s,part,q,want,pool)
        # Only test that a usable shot exists. Actual duration is not known yet.
        ranks=self.compare(pool,s,part,q,want,.50,prev)
        if ranks:
            best=ranks[0][3]
            print(f"视觉候选 {i:02}.{key[1]}  {best['name']}  图文相似度 {best['mean']:.3f}  配音后确定剪点")
        return [(_r(score),dict(a,start=win['start']),hits) for score,a,hits,win in ranks]

    def conform(self,scenes,timeline,cues,fps,base):
        """After narration, choose a complete source range and freeze it for review."""
        import mix
        prior=None
        for scene,tm,cc in zip(scenes,timeline,cues):
            if scene['kind']!='material':
                prior=None
                continue
            old=scene['clips']
            fresh=[]
            before=deepcopy(self.history)
            for j,c in enumerate(old):
                key=(scene['number'],c['cue'])
                s,part,q,want,pool=self.alternatives[key]
                sec=(c['last']-c['first'])/fps
                ranks=self.compare(pool,s,part,q,want,sec,prior)
                while ranks:
                    _,a,hits,w=ranks[0]
                    try:
                        checks=media_render.inspect_asset(self.root/a['name'],a['kind'],w['start'])
                        if not any('接近纯色' in msg for msg in checks['warnings']):
                            break
                    except ValueError:
                        pass
                    ranks.pop(0)
                if not ranks:
                    import motion, transitions
                    number=key[0]
                    msg=f'第 {number} 镜字幕 {key[1]} 需要 {sec:.2f} 秒，未找到画质、动作和时长均满足要求的连续素材'
                    required=any(self.alternatives[number,x['cue']][1].get(k)
                                 for x in old for k in ('required','id'))
                    if required or not self.original:
                        raise ValueError(msg+'。请补充素材或拆分字幕。')
                    self.history=before
                    for x in old:
                        self.decisions.pop((number,x['cue']),None)
                    self.fallbacks[number]=msg
                    scene.clear()
                    scene.update(deepcopy(self.original[number-1]))
                    for field in ('_media','_pairs','bridge'):
                        scene.pop(field,None)
                    scene['transition_frames']=transitions.count(scene,fps,motion.span(tm)+1)
                    if scene['kind']=='diagram':
                        motion.bind(scene,tm,cc,fps)
                    prior=None
                    print(msg+'，整镜改用原分镜。',flush=True)
                    break
                checked=dict(a,**checks)
                checked['start']=w['start']
                clip=mix.clip_for(s,part,q,checked)
                if w.get('crop_score') is not None:
                    clip['focus']=w['focus']
                if w['out'] is not None:
                    clip['scan_end']=w['segment_end']
                if w['moment']=='impact' and w['peak'] is not None:
                    clip['peak_offset']=round((w['peak']-w['start'])*fps)
                if w['out'] is None:
                    self.history.setdefault(a['sha256'],[])
                if w['out'] is not None:
                    self.history.setdefault(a['sha256'],[]).append((w['start'],w['out']))
                prior=a['sha256']
                fresh.append(clip)
                reasons=['图文相似度、清晰度和动静综合排序']
                if w.get('crop_score') is not None:
                    reasons.append(f"比较九种取景，采用焦点 {w['focus']}，局部图文相似度 {w['crop_score']:.3f}")
                if part.get('action') or mix.ACT.search(q):
                    reasons.append('检测到画面运动，请复看是否确为所需动作')
                if part.get('in') is not None:
                    reasons.append('遵守分镜指定的入点')
                elif w['out'] is not None:
                    reasons.append({'impact':'开头寻找可配音效的运动峰值','calm':'保留较稳的时段',
                                    'settle':'动作从强到弱','active':'选择动作较明显的时段',
                                    'auto':'保留连续、清晰的画面'}[w['moment']])
                if w['overlap']>0:
                    reasons.append('与前段有重叠，请确认重复是否必要')
                if w['relative']<.025 or (len(ranks)>1 and w['points']-ranks[1][0]<.55):
                    reasons.append('视觉区分度较低，请复看')
                decision=dict(shot=key[0],cue=key[1],query=q,first=c['first'],last=c['last'],
                              uncertain=any('请复看' in t or '请确认' in t for t in reasons),seconds=_r(sec),chosen=w,options=[r[3] for r in ranks[:3]],reasons=reasons,
                              excluded=[a['name'] for _,a,_ in pool if a['sha256'] in self.analysis
                                               and all(a['sha256']!=r[1]['sha256'] for r in ranks)])
                self.decisions[key]=decision
                print(f"采用 {key[0]:02}.{key[1]}  {a['name']}   {w['start']:.3f} → {w['out'] if w['out'] is not None else '照片'}   {sec:.3f} 秒",flush=True)
            if scene['kind']!='material':
                continue
            scene['clips']=fresh
            mix.sync(scene,tm,cc,fps)
        return scenes

    def freeze(self,data,scenes,folder,report):
        """Save only used assets. A review pass never needs model access or new recordings."""
        import mix
        for raw,actual,row in zip(data['scenes'],scenes,report['shots']):
            if row['shot'] in self.fallbacks:
                raw.pop('_media',None)
                msg=self.fallbacks[row['shot']]
                row['selected']=[]
                for part in row['parts']:
                    part['reason']=msg+'，保留原分镜'
                report['repairs'].append(dict(shot=row['shot'],cue=1,discard='预选素材',reason=msg,change='保留原分镜'))
            if actual['kind']!='material':
                continue
            clips=deepcopy(actual['clips'])
            raw['_media']=clips
            row['selected']=[c['sha256'][:12] for c in clips]
            for part,c in zip(row['parts'],clips):
                for name in ('first','last'):
                    c.pop(name,None)
                decision=self.decisions[(actual['number'],c['cue'])]
                part['reason']='。'.join(decision['reasons'])
                part['candidates']=[dict(id=o['id'],title=o['name'],score=o['points'],hits=[])
                                    for o in decision['options']]
        mix.stage(data,self.root,folder)
        mix.activate([deepcopy(s) for s in data['scenes']],folder)
        folder=Path(folder)
        (folder/'vision').mkdir(exist_ok=True)
        def thumb(row,t):
            frames=self.thumbs.get(row['id'])
            if not frames:return
            when=min(frames,key=lambda x:abs(x-t))
            rel=f"vision/{row['id']}-{round(when*1000)}.jpg"
            (folder/rel).write_bytes(frames[when])
            row.update(thumb=rel,thumb_time=when)
        for item in self.inventory:
            thumb(item,(item['start']+item['end'])/2)
        for decision in self.decisions.values():
            for row in decision['options']:
                thumb(row,(row['start']+(row['out'] or 0))/2)
        report['vision']=dict(model=self.model.name,inventory=self.inventory,issues=self.issues,
                              fallbacks=self.fallbacks,decisions=list(self.decisions.values()))
