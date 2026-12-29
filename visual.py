"""Visual search and shot planning. Deterministic, data-only and local."""
from __future__ import annotations
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import components
import bridge
import transitions

EXTRA = {
    'ratio': '占比 扇形 刻度 百分之 百分比 比例 环形 填满 百分数 % ％',
    'question': '谜题 悬念 提问 疑问 问号 为什么 怎么 难道 究竟',
    'ending': '片尾 收尾 结尾 落定 记住 总结 回到开头 回扣 揭晓',
    'compare': '对照 并排 左右 对比 比较 区别 两侧 天平 同时 分屏 一边',
    'cause': '变成 导致 连锁 影响 触发 因果 因为 所以 产生 转化 箭头',
    'study': '资料 研究 实验 标记 论文 报告 样本 数据来源 原文 问卷 划线 调查 高亮',
    'quote': '引述 引用 原话 引语 引号 摘录 名言',
    'dialogue': '消息 往来 来回 一问一答 气泡 对话 回复 发出 收到 回信 发送',
    'zoom': '推近 放大 拉近 聚焦 特写 局部 镜头 细节 观察',
    'steps': '顺序 顺次 先后 节点 分步 第一步 流程 步骤 路线 沿着 依次 时间线',
}
LABEL = {'carry':'跟随物件','cut':'直切','dissolve':'叠化','iris':'圆形揭幕','wipe':'擦除',
         'push_left':'向左推','push_right':'向右推'}
ROLES = {'fact':('study','ratio'), 'question':('question',),
         'example':('dialogue','zoom'), 'view':('compare','ending','cause')}
SLOTS = ('picture','left','right')
KEYS = {'query','params','pick','reason','motif','anchor','flow','follow'}


def _short(value, name, limit=120):
    if (not isinstance(value,str) or not 1 <= len(value.strip()) <= limit
            or len(value)>limit or not value.isprintable()):
        raise ValueError(f'{name} 需要 1 至 {limit} 字的单行文字')
    return value.strip()


def rank(query, narration='', *, role='', index=None, total=None, history=(), params=None):
    """Rank by visible actions first. Never fabricate missing data for a match."""
    rows = []
    counts = Counter(history)
    for key, spec in components.CATALOG.items():
        words = sorted(set(spec['cues']) | set(EXTRA.get(key,'').split()), key=lambda s:(-len(s),s))
        def matches(line):
            found = []
            for w in words:
                if w in line and not any(w in prior for prior in found):
                    found.append(w)
            return found[:5]
        visible = matches(query)
        spoken = [w for w in matches(narration) if w not in visible]
        score = sum(8+min(4,len(w)) for w in visible) + min(6,len(spoken)*2)
        tags = []
        if visible:tags.append('动作或对象命中'+'、'.join(visible))
        if spoken:tags.append('口播提到'+'、'.join(spoken))
        if key in ROLES.get(role,()):
            score += 2
            tags.append('适合这个段落')
        if (key=='question' and index==0) or (key=='ending' and total and index==total-1):
            score += 5
            tags.append('开场' if index==0 else '片尾')
        if key=='ending' and total and index!=total-1:
            score -= 9
        if counts[key]:
            adjacent = history[-1]==key
            score -= min(counts[key]*2,6)+(7 if adjacent else 0)
            tags.append('紧邻同款，降权' if adjacent else '前面用过，降权')
        blocked = []
        if params is not None:
            required = set(spec['required'])
            allowed = required | set(spec['optional'])
            absent = required-set(params)
            unused = set(params)-allowed
            if absent:blocked.append('缺少 '+', '.join(sorted(absent)))
            if unused:blocked.append('放不下 '+', '.join(sorted(unused)))
            if not blocked:
                score += 3*len(set(params)-{'heading','sub'})
        rows.append(dict(id=key,name=spec['name'],score=score,
                         fit='，'.join(tags) or '未命中明显线索',
                         blocked='，'.join(blocked)))
    return sorted(rows,key=lambda r:(-r['score'],r['id']))


def _join(previous, current, manual):
    if manual is not None:
        return manual, '本镜指定'
    cut = {'type':'cut','seconds':0}
    if not previous:return cut,'从首帧开始'
    flow = current['flow']
    same = current['motif'] and current['motif']==previous['motif']
    if flow=='beat':return cut,'让关键动作直接落在切点上'
    if flow=='return':return {'type':'push_right','seconds':.38},'回到前面的情景，反向推回'
    if flow=='forward':return {'type':'push_left','seconds':.38},'跟随动作向前推进'
    if flow=='focus' or current['pick']=='zoom':
        return {'type':'iris','seconds':.42,'center':current['anchor'] or ([559,450] if current['pick']=='zoom' else [960,490])},'从主体位置揭开细节'
    if same and current['anchor'] and previous['anchor'] and math.dist(current['anchor'],previous['anchor'])<130:
        return cut,'共同主体“'+current['motif']+'”位置相近，匹配切换'
    if flow=='reflect' or current['pick']=='ending':
        return {'type':'dissolve','seconds':.38},'给观众留出回味的时间'
    if same:
        return {'type':'dissolve','seconds':.25},'保留“'+current['motif']+'”的视觉联系'
    if current['pick'] in ('steps','compare','dialogue','cause'):
        if previous['transition']['type']=='push_left':return cut,'连续推进后停顿'
        return {'type':'push_left','seconds':.33},'引入另一面或下一个动作'
    if current['pick'] in ('ratio','study','quote') and previous['transition']['type']!='wipe':
        return {'type':'wipe','seconds':.33},'揭开资料，转到证据'
    return cut,'内容已换，直接切入'


def _shot(scene, index, total, rows, symbols):
    v = scene['visual']
    if not isinstance(v,dict) or set(v)-KEYS:
        raise ValueError('请检查 visual 字段，见 VISUAL.md')
    if scene.get('kind','diagram')!='diagram' or any(k in scene for k in ('image','video')):
        raise ValueError('使用 visual 时请用 diagram，不能替换指定媒体')
    query = _short(v.get('query'),'visual.query')
    pick = _short(v.get('pick','auto'),'visual.pick',32)
    if pick not in ('auto','original') and pick not in components.CATALOG:
        raise ValueError(f'未知组件 {pick}')
    params = v.get('params',{})
    if not isinstance(params,dict) or len(params)>12:
        raise ValueError('visual.params 须是组件参数对象')
    reason = _short(v['reason'],'visual.reason',240) if 'reason' in v else ''
    motif = _short(v['motif'],'visual.motif',32) if 'motif' in v else ''
    anchor = v.get('anchor')
    if 'anchor' in v and (not motif or not isinstance(anchor,list) or len(anchor)!=2 or not all(
            type(a) is int and 0<=a<limit for a,limit in zip(anchor,(1920,1080)))):
        raise ValueError('anchor 应配合 motif 使用，填主体在画布内的整数坐标 [x,y]')
    flow = v.get('flow','auto')
    if flow not in ('auto','forward','return','focus','beat','reflect'):
        raise ValueError('不支持的 visual.flow')
    composition = None
    if 'stage' in scene:
        import stage
        if 'draw' in scene or 'params' in v or pick!='auto':
            raise ValueError('stage 独占本镜构图。不要再填 draw、visual.params 或手选组件')
        assembled,composition=stage.compose(scene['stage'], query, symbols)
        scene=dict(scene,draw=assembled)
        del scene['stage']
    original = 'draw' in scene
    if original and (params or pick not in ('auto','original')):
        raise ValueError('独立 draw 与组件不能同时占满画布，局部绘图请放进 picture、left 或 right')
    if pick=='original' and not original:raise ValueError('原创镜需要 draw')
    previous = rows[-1] if rows else None
    candidates = rank(query, str(scene.get('text','')), role=scene.get('role',''),
                      index=index,total=total,history=[r['pick'] for r in rows],
                      params=None if original else params)
    s = dict(scene,kind='diagram')
    s.pop('visual')
    if composition:
        key = 'stage'
        why = composition['reason']+('。'+reason if reason else '')
    elif original:
        key = 'original'
        why = reason or '保留本镜按题意绘制的完整构图与运动'
    else:
        eligible = [r for r in candidates if not r['blocked'] and (pick=='auto' or r['id']==pick)]
        if not eligible:
            item = candidates[0] if pick=='auto' else next(r for r in candidates if r['id']==pick)
            raise ValueError(f"没有参数合适的组件。{item['id']} {item['blocked']}。请补全或改用原创 draw")
        match = eligible[0]
        key = match['id']
        if pick=='auto' and (match['score']<=0 or
                (match['fit']=='未命中明显线索' and candidates[0]['blocked'])):
            raise ValueError('未找到合适组件，请写清对象与动作或按题意自绘')
        if pick!='auto' and not reason:raise ValueError('手选组件请填写 visual.reason 说明取舍')
        why = reason or match['fit']+'，能容纳本镜参数'
        s['draw'] = components.draw(key,params)
        # Keep the complete unwrapped heading available for the claim checker.
        s['heading'] = params['heading']
    top = candidates[:3]
    if not original and key not in [r['id'] for r in top]:
        top.append(next(r for r in candidates if r['id']==key))
    for r in top:
        r['selected'] = r['id']==key
        r['decision'] = why if r['selected'] else (r['blocked'] or (
            ('本镜采用组合。' if composition else '需要独立构图。')+why if original else '与本镜的动作、位置或节奏匹配较弱' if pick=='auto' else '手选了其他构图。'+why))
    row = dict(shot=index+1,query=query,pick=key,reason=why,motif=motif,anchor=anchor,flow=flow,
               mode='original' if original else 'auto' if pick=='auto' else 'manual',
               illustration=original or any(k in params for k in SLOTS),candidates=top)
    if composition:
        row.update(stage=composition,mode='stage',illustration=composition['illustration'])
    if 'transition' in scene:transitions.validate(scene,index)
    s['transition'],row['handoff'] = _join(previous,row,scene.get('transition'))
    row['transition'] = s['transition']
    return s,row


def design(data):
    """Return a new render plan and the actual decisions. Source data stays editable."""
    scenes = data.get('scenes')
    if not isinstance(scenes,list):return data,[]
    use = data.get('visual_design',False)
    if type(use) is not bool:raise ValueError('visual_design 应为布尔值')
    smart=data.get('orchestration',False)
    if type(smart) is not bool:raise ValueError('orchestration 应为布尔值')
    active = smart or use or any(isinstance(s,dict) and 'visual' in s for s in scenes)
    if active and not 1<=len(scenes)<=50:raise ValueError('自动视觉设计每期支持 1 至 50 镜')
    result, rows = [],[]
    for i,scene in enumerate(scenes):
        if not isinstance(scene,dict):
            if active:raise ValueError(f'第 {i+1} 镜缺少分镜对象')
            continue
        try:
            if 'stage' in scene and not smart:raise ValueError('stage 需要在根级开启 orchestration')
            if active:
                if 'visual' not in scene:raise ValueError('请为每镜填写 visual.query，可保留原来的 draw')
                manual='transition' in scene
                opts=scene['visual']
                scene,row = _shot(scene,i,len(scenes),rows,data.get('symbols',{}))
                scene.pop('_pairs',None)
                follow=opts.get('follow')
                if 'follow' in opts and (not smart or not i or manual or
                    (follow is not False and (not isinstance(follow,str) or not follow.strip()))):
                    raise ValueError('follow 仅用于开启智能编排后的非首镜，填本期符号名或 false，勿同时强制转场')
                if smart and i and not manual and (row['flow']=='auto' or follow):
                    pairs=bridge.candidates(result[-1],scene,follow)
                    if follow and not pairs:raise ValueError('指定跟随的符号需在相邻两镜中各用 use 放置一次')
                    if pairs:
                        scene['_pairs']=pairs
                        row['follow_candidates']=[p['name'] for p in pairs]
                rows.append(row)
                result.append(scene)
            if 'transition' in scene:transitions.validate(scene,i)
        except ValueError as exc:raise ValueError(f'第 {i+1} 镜视觉设计错误。{exc}') from exc
    if not active:return data,[]
    new = dict(data,scenes=result)
    new.pop('visual_design',None)
    new.pop('orchestration',None)
    return new,rows


def _contact_sheet(rows, folder, scenes):
    """Keep reference content expressly separate from the rendered shot."""
    from PIL import Image, ImageDraw
    import art
    import diagram
    cache = {}
    def tile(s):
        return diagram.render(s,4.8,.8).resize((400,225), Image.Resampling.LANCZOS)
    for start in range(0,len(rows),5):
        group = rows[start:start+5]
        page = Image.new('RGB',(1680,88+len(group)*294),'#0B1326')
        d = ImageDraw.Draw(page)
        art.say(d,(23,38),'本期实际构图',30,art.MINT,396,'lm')
        art.say(d,(435,38),'前三候选    /    以下是库内示例，用于比较构图，示例文字不进片',27,art.CREAM,1215,'lm')
        for y,row in enumerate(group):
            pos = 75+y*294
            i = row['shot']
            if scenes[i-1]['kind']=='material':
                with Image.open(folder/'frames'/f'{i:02}-1-2.jpg') as im:
                    page.paste(im.resize((400,225)),(19,pos))
            else:
                page.paste(tile(scenes[i-1]),(19,pos))
            art.say(d,(22,pos+249),f"{i:02}    {row['pick']}    {LABEL[row['transition']['type']]}",23,art.MINT,390,'lm')
            for j,r in enumerate(row['candidates'][:3],1):
                key = r['id']
                if key not in cache:
                    demo = dict(draw=components.draw(key, components.CATALOG[key]['example']))
                    diagram.validate(demo)
                    cache[key] = tile(demo)
                x = 19+j*414
                page.paste(cache[key],(x,pos))
                color = art.GOLD if r['selected'] else art.PALE
                if r['selected']:d.rectangle((x,pos,x+399,pos+224),outline=color,width=3)
                art.say(d,(x+3,pos+249),f"{r['name']}    {r['score']}"+('    采用' if r['selected'] else ''),22,color,390,'lm')
        page.save(folder/('candidates.jpg' if not start else f'candidates-{start//5+1}.jpg'),quality=91,subsampling=0)


def report(data, folder, info):
    _,rows = design(data)
    if not rows:return {}
    notes = ['视觉手记','', '按画面和旁白检索。分数用于比较候选，不代表可信度。']
    for row,scene in zip(rows,info['scenes']):
        if scene['kind']=='material':
            row.update(mode='media',pick='media',illustration=False,candidates=[],
                       reason=' → '.join(c['title'] for c in scene['clips']),
                       query=' / '.join(c.get('query',c['title']) for c in scene['clips']),
                       handoff='按实际字幕剪接，见素材导演台')
            row.pop('stage',None)
            row.pop('follow_candidates',None)
        if scene.get('bridge'):
            b=scene['bridge']
            row['bridge']=b
            row['transition']=scene['transition']
            row['handoff']=f"跟随“{b['name']}”的实际位置、大小和转角重绘。{b['frames']} 帧"
            if b.get('companions'):
                row['handoff']+=f"。另有 {len(b['companions'])} 组配件一起移动"
        if 'bridge_note' in scene:row['handoff']+='。'+scene['bridge_note']
        t = row['transition']
        if scene['transition']!=t or scene['kind'] not in ('diagram','material'):
            raise RuntimeError('视觉计划与渲染时间线不符')
        row['start_frame'] = scene['timing']['start_frame']
        row['transition_frames'] = scene['transition_frames']
        notes += ['', f"{row['shot']:02}    {row['query']}",
                  f"采用  {row['pick']}    {row['reason']}",
                  f"衔接  {LABEL[t['type']]}    {row['handoff']}"]
        for r in row['candidates']:
            notes.append(f"  {'✓' if r['selected'] else '·'} {r['name']}  {r['score']}    {r['fit']}    {r['decision']}")
    summary = dict(components=sum(r['pick'] not in ('original','media') for r in rows),
                   auto=sum(r['mode']=='auto' for r in rows),
                   original=sum(r['pick']=='original' for r in rows),
                   illustrated=sum(r['illustration'] for r in rows),
                   joins=dict(Counter(r['transition']['type'] for r in rows[1:])))
    if data.get('orchestration'):
        summary['compositions']=sum(r['pick']=='stage' for r in rows)
        summary['bridges']=sum(bool(r.get('bridge')) for r in rows)
    (folder/'视觉手记.txt').write_text('\n'.join(notes)+'\n',encoding='utf-8')
    (folder/'visual.json').write_text(json.dumps(dict(summary=summary,shots=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    _contact_sheet(rows,folder,info['scenes'])
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description='查看内置组件候选和示例参数。离线检索，不保存输入。')
    p.add_argument('query',help='画面里的对象和动作')
    p.add_argument('--text',default='',help='同镜口播')
    args=p.parse_args()
    for item in rank(args.query,args.text)[:3]:
        key=item['id']
        print(key,item['name'],item['score'],item['fit'])
        print(json.dumps(components.CATALOG[key]['example'],ensure_ascii=False))
