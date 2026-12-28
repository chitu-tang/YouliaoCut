"""Per-package prop library. Resolve once, render a portable plan, learn after verification."""
from __future__ import annotations
from collections import defaultdict
from copy import deepcopy
import json

from PIL import Image, ImageChops, ImageDraw, ImageStat

import art
import asset_match
import collection_view
import diagram
import motion
import shelf
import transitions
import visual

CATALOG = '打开组件库.html'
STATUS = {'reused':'自动复用', 'added':'新入库', 'existing':'已有同图', 'pending':'待入库',
          'miss':'未检出', 'skipped':'未入库', 'preview':'匹配预览'}
# Partial motion, full-size stills and elements that enter late in a shot.
PROBES = (.55,.80,.24,.94,.12)


def _save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def _size(nodes):
    mask=Image.new('RGBA',(1920,1920))
    d=ImageDraw.Draw(mask)
    for p in (0,.25,.5,.75,1):
        diagram._paint(d,nodes,p,complex(960,960))
    box=mask.getbbox()
    return [x-960 for x in box] if box else None


def catalog(query=None, refresh=False):
    """Read usable records without printing script data or loading old episodes."""
    records,warnings=shelf.read()
    for warning in warnings:print('提示', warning)
    print('本机自绘组件',len(records),'件')
    if refresh:
        if shelf.ROOT.is_symlink():raise ValueError('请使用普通的本地组件库目录')
        shelf.ROOT.mkdir(exist_ok=True)
        collection_view.gallery(records,shelf.ROOT/CATALOG)
        print('本机组件库页面已更新。')
        return
    if query is None:
        for rec in records:
            print(rec['name'], ' / '.join(rec['tags']), rec['id'][:12])
        return
    shelf.check_labels(query,[])
    best, top = asset_match.match(query, records)
    print('自动匹配 '+best['name'] if best else '无唯一可靠匹配，请为这个对象原创绘图。')
    by_id={r['id']:r for r in records}
    for r in top:
        rec=by_id[r['id']]
        print(r['name'],r['score'],r['reason'],'抽样外框 [左,上,右,下]',_size(rec['nodes']),
              '保守半径',round(shelf.radius(rec['nodes']),1),'图形指纹',rec['id'][:12])


def _uses(nodes):
    for node in nodes:
        if node['op']=='use':yield node['name']
        elif node['op']=='group':yield from _uses(node['children'])


def _paths(nodes, expanded, symbols, found, path=()):
    """Walk the source and actual compiled timeline in parallel, retaining symbol identity."""
    if len(nodes)!=len(expanded):raise ValueError('原画和渲染树的长度不一致')
    for i,(a,b) in enumerate(zip(nodes,expanded)):
        key=path+(i,)
        if a['op']=='use':
            found[a['name']].append(key)
            _paths(symbols[a['name']],b['children'],symbols,found,key)
        elif a['op']=='group':
            _paths(a['children'],b['children'],symbols,found,key)


def _node(nodes, path):
    for i in path[:-1]:nodes=nodes[i]['children']
    return nodes[path[-1]]


def _render(scene, fps, j):
    tm=scene['timing']
    last=tm['end_frame']-tm['start_frame']-1
    active=motion.span(tm)
    im=diagram.render(scene,min(j,active)/fps,min(1,j/max(1,active)))
    im=art.overlay(im,scene,scene['cues'],(tm['start_frame']+j)/fps)
    fade=scene.get('fade_out',0)
    if fade>0 and (last-j)/fps<fade:
        im=Image.blend(Image.new('RGB',im.size,art.OUT),im,art.ease((last-j)/fps/fade))
    return im


def _times(nodes, paths):
    """Also sample short appearances inside their containing groups' time windows."""
    for path in paths:
        lo,hi=0,1
        items=nodes
        for part in path:
            node=items[part]
            lo=max(lo,node.get('at',0))
            hi=min(hi,node.get('off',1))
            if node.get('motion',{}).get('type') in ('pop','slide','trace'):
                lo=max(lo,motion.window(node)[0])
            items=node['children']
        if hi>lo:yield (lo+hi)/2
        for child in items:
            a=max(lo,child.get('at',0))
            b=min(hi,child.get('off',1))
            if b>a:yield (a+b)/2


def _visible(scene, paths, fps, cache):
    """Counterfactual raster check. A reference alone does not establish visible reuse."""
    altered=dict(scene,draw=deepcopy(scene['draw']))
    for loc in paths:
        node=_node(altered['draw'],loc)
        node.clear()
        node.update(op='circle',x=0,y=0,r=1,fill='none')
    tm=scene['timing']
    last=motion.span(tm)
    sampled=set()
    for pos in (*PROBES,*_times(scene['draw'],paths)):
        j=max(scene['transition_frames'],round(last*pos))
        if j>last or j in sampled:continue
        if len(sampled)>=12:break
        sampled.add(j)
        if j not in cache:
            if len(cache)>=5:cache.pop(next(iter(cache)))
            cache[j]=_render(scene,fps,j)
        orig=cache[j]
        absent=_render(altered,fps,j)
        rgb=ImageChops.difference(orig,absent).split()
        mask=ImageChops.lighter(ImageChops.lighter(rgb[0],rgb[1]),rgb[2])
        mask=mask.point([0]*12+[255]*244)
        pixels=mask.histogram()[255]
        if pixels>=80:
            return (dict(shot=scene['number'],frame=tm['start_frame']+j,bbox=list(mask.getbbox()),
                         changed_pixels=pixels,paths=[list(loc) for loc in paths]),orig,absent)
    return None


def _trial(data):
    expanded=diagram.expand(data)
    if 'cover_draw' in expanded:diagram.validate(dict(draw=expanded['cover_draw']))
    for scene in expanded.get('scenes',[]):
        if isinstance(scene,dict) and 'draw' in scene:diagram.validate(scene)


def _proof_page(subset, actual, path):
    # Thumbnail of the exported MP4, followed by a reconstruction with just this object removed.
    im=Image.new('RGB',(1180,84+len(subset)*316),'#101E34')
    d=ImageDraw.Draw(im)
    art.say(d,(26,41),'成片解码帧',30,art.MINT,490,'lm')
    art.say(d,(605,41),'同一时刻，移除这一件插画',29,art.CREAM,540,'lm')
    for i,(row,hit,before,after) in enumerate(subset):
        y=78+i*316
        shot=actual[hit['frame']]
        for x,img in [(24,shot),(604,after)]:
            im.paste(img,(x,y))
        art.say(d,(521,y+125),str(i+1).zfill(2),34,art.PALE,64,'lm')
        art.say(d,(24,y+291),row['name']+'    '+STATUS[row['status']]+'   '+row['id'][:12],
                23,art.MINT,555,'lm')
        art.say(d,(604,y+291),f"第 {hit['shot']} 镜    第 {hit['frame']} 帧    改变 {hit['changed_pixels']} 像素",
                22,art.PALE,550,'lm')
    im.save(path,quality=93,subsampling=0)


class Session:
    """Never deserialize library decisions from a user-supplied project."""
    def __init__(self,enabled=True):
        self.enabled=enabled
        self.active=False
        self.records=[]
        self.rows={}
        self.chosen={}
        self.warnings=[]
        self.proofs=[]

    def resolve(self, data):
        self.__init__(self.enabled)
        if 'library' not in data:return data
        settings=data['library']
        if not isinstance(settings,dict) or len(settings)>24:
            raise ValueError('library 须是最多 24 件的组件说明对象，见 GROWTH.md')
        source=data.get('symbols',{})
        if not isinstance(source,dict):raise ValueError('symbols 应为对象')
        symbols=dict(source)
        locked=dict(data,symbols=symbols)
        del locked['library']
        if not self.enabled:return locked
        if not settings:return locked
        self.active=True
        self.records,self.warnings=shelf.read()
        for key,spec in settings.items():
            if not isinstance(spec,dict) or set(spec)-{'query','tags','mode'}:
                raise ValueError('library 每件只接受 query、tags 和 mode，不能指定文件或组件编号')
            mode=spec.get('mode','auto')
            if mode not in ('auto','new'):raise ValueError('组件 mode 只能填写 auto 或 new')
            query=spec.get('query',key)
            tags=spec.get('tags',[])
            shelf.check_labels(query,tags)
            rec,top=asset_match.match(query,self.records) if mode=='auto' else (None,[])
            if rec is not None:
                symbols[key]=rec['nodes']
                self.chosen[key]=rec
            elif key not in symbols:
                raise ValueError(f'“{query}”没有唯一可靠的本地匹配。请在 symbols 为“{key}”画出本期原图后再试。')
            self.rows[key]=dict(symbol=key,query=query,name=rec['name'] if rec else query,
                                tags=tags,mode=mode,matched=bool(rec),fallback=key in source,
                                candidates=top,shots=[],status='miss',reason='未在正片中检出可见使用')
        if self.chosen:
            try:
                _trial(locked)
            except ValueError as exc:
                # Restore supplied alternatives, then keep as many compatible matches as fit.
                recoverable=[k for k in self.chosen if k in source]
                for k in recoverable:symbols[k]=source[k]
                try:_trial(locked)
                except ValueError:
                    names='、'.join(r['name'] for r in self.chosen.values())
                    raise ValueError(f'{exc}。匹配了 {names}，如图形超限，请为相关对象提供简化图并用 mode=new') from exc
                for k in recoverable:
                    symbols[k]=self.chosen[k]['nodes']
                    try:_trial(locked)
                    except ValueError:
                        symbols[k]=source[k]
                        self.chosen.pop(k)
                        row=self.rows[k]
                        row.update(matched=False,name=row['query'],incompatible=True)
                        self.warnings.append(f'{k} 的库内版本无法用于本次构图，改用本期画法')
        if len(json.dumps(locked,ensure_ascii=False,indent=2).encode('utf-8'))>=2_000_000:
            raise ValueError('内嵌插图后工程超过 2 MB，请简化绘图或减少组件')
        return locked

    def summary(self):
        for s in self.rows.values():
            print('组件',s['symbol'],'→',s['name'],
                  '已匹配，需检查画面' if s['matched'] else '采用本期绘图')
        for w in self.warnings:print('组件库提示',w)

    def trace(self,data,info):
        """Run before committing the film. Do not save anything to the local library here."""
        if not self.active:return
        source,_=visual.design(data)
        symbols=data['symbols']
        # Apply this to the full dependency graph, before accepting an outer component.
        # The source passed diagram.expand, so cycles and excessive depth are already blocked.
        def registered(name):
            return name in self.rows and all(registered(child) for child in _uses(symbols[name]))
        for initial,scene in zip(source['scenes'],info['scenes']):
            if scene['kind']!='diagram':continue
            found=defaultdict(list)
            _paths(initial['draw'],scene['draw'],symbols,found)
            cache={}
            for key,row in self.rows.items():
                if key not in found:continue
                locs=found[key]
                nodes=_node(scene['draw'],locs[0])['children']
                if key not in self.chosen:
                    # Nested, unregistered drawings may be private. Do not silently promote them.
                    if not registered(key):
                        row.update(status='skipped',reason='含未登记的子图，保留在本期工程')
                        continue
                    try:
                        self.chosen[key]=shelf.make(row['query'],row['tags'],nodes,'0'*64)
                    except ValueError as exc:
                        row.update(status='skipped',reason=str(exc))
                        continue
                rec=self.chosen[key]
                if any(_node(scene['draw'],p)['children']!=rec['nodes'] for p in locs):
                    raise ValueError('实际渲染图形与候选指纹不一致')
                seen=_visible(scene,locs,info['fps'],cache)
                if not seen:continue
                hit,before,after=seen
                if not row['shots']:
                    row.update(status='preview' if row['matched'] else 'pending',id=rec['id'],
                               origin=rec['origin'] if row['matched'] else None,
                               reason='已抽样检出图形像素')
                    self.proofs.append((row,hit,before.resize((480,270),Image.Resampling.LANCZOS),
                                        after.resize((480,270),Image.Resampling.LANCZOS)))
                row['shots'].append(hit)

    def _commit(self,film):
        by_id={r['id']:r for r in self.records}
        queue={}
        for key,row in self.rows.items():
            if row['status']=='preview':
                row.update(status='reused',reason='自动选中并在正片中检出')
            if row.get('incompatible') and row['status']=='pending':
                row.update(status='skipped',reason='本期使用简化版，保留库内原图')
            if row['status']=='pending' and row['id'] not in by_id:
                rec=self.chosen[key]
                queue.setdefault(rec['id'],dict(rec,origin=film))
        saved=[]
        if queue:
            saved,notes=shelf.add(list(queue.values()))
            self.warnings.extend(notes)
            records,notes=shelf.read()
            self.warnings.extend(notes)
            by_id={r['id']:r for r in records}
        for row in self.rows.values():
            if row['status']!='pending':continue
            uid=row['id']
            if uid not in by_id:
                row.update(status='skipped',reason='写入失败或组件库已满，请看提示')
                continue
            row.update(origin=by_id[uid]['origin'])
            if uid in saved:
                row.update(status='added',reason='通过音画检查且已存入本地库')
                saved.remove(uid)
            else:
                row.update(status='existing',reason='同一幅图已收藏，不重复写入')
        if queue and by_id and not shelf.ROOT.is_symlink():
            try:
                collection_view.gallery(list(by_id.values()),shelf.ROOT/CATALOG)
            except (OSError,ValueError,RuntimeError) as exc:
                self.warnings.append('画册未更新，可运行 --refresh-library。'+str(exc)[:120])
        return len(by_id)

    def finish(self,folder,film=None):
        if not self.active:return
        actual={}
        if film and self.proofs:
            indices=sorted({hit['frame'] for _,hit,_,_ in self.proofs})
            actual=transitions._decode(folder/'build/film.mp4',indices)
            for row,hit,before,after in self.proofs:
                decoded=actual[hit['frame']]
                error=ImageStat.Stat(ImageChops.difference(before,decoded))
                hit['decoded_mae']=round(sum(error.mean)/3,3)
                if hit['decoded_mae']>15:
                    raise RuntimeError('成片帧与对应构图不一致，请核查渲染结果')
        total=self._commit(film) if film else len(self.records)
        cards=[]
        for key,row in self.rows.items():
            if row['shots']:
                shots=' / '.join(str(i['shot']) for i in row['shots'])
                cards.append((self.chosen[key],STATUS[row['status']],shots))
        records=list(self.rows.values())
        summary=dict(before=len(self.records),after=total,
                     added=sum(r['status']=='added' for r in records),
                     reused=len({r['id'] for r in records if r['status']=='reused'}),
                     reuse_shots=sorted({h['shot'] for r in records if r['status']=='reused' for h in r['shots']}))
        output=dict(preview=not bool(film),film=film,summary=summary,items=records,warnings=list(dict.fromkeys(self.warnings)))
        _save(folder/'library.json',output)
        text=['本期组件记录' if film else '匹配预览    未写入本机库',
              f"库内 {summary['before']} → {total} 件   新增 {summary['added']} 件   自动复用 {summary['reused']} 件",
              '镜号从 1 开始，帧号从 0 开始。仅记录通过抽帧检查的可见用途。']
        for r in records:
            text+=['',f"{r['query']}    {STATUS[r['status']]}    {r['reason']}"]
            if r['shots']:
                text+=['图形    '+r['id'],'原片    '+(r['origin'] or '未入库'),
                       '可见    '+'、'.join(f"第 {x['shot']} 镜（帧 {x['frame']}）" for x in r['shots'])]
            for item in r['candidates']:text.append(f"候选    {item['name']}    {item['score']}    {item['reason']}")
        text.extend('提示    '+w for w in output['warnings'])
        (folder/'组件记录.txt').write_text('\n'.join(text)+'\n',encoding='utf-8')
        print(text[1],flush=True)
        for r in records:
            if r['status'] in ('skipped','miss'):print(r['query'], r['reason'])
        for msg in output['warnings']:print('组件库提示',msg)
        for n in range(0,len(cards),12):
            collection_view.sheet(cards[n:n+12],folder/('本期组件.jpg' if not n else f'本期组件-{n//12+1}.jpg'))
        if actual:
            for n in range(0,len(self.proofs),4):
                _proof_page(self.proofs[n:n+4],actual,
                            folder/('画面核验.jpg' if not n else f'画面核验-{n//4+1}.jpg'))
        return summary
