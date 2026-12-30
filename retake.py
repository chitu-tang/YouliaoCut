"""Authorize a small, explicit set of possible second readings before the first call."""
from __future__ import annotations

from pathlib import Path
import uuid
import doubao_directed as api
from doubao_probe import units, price


def alternate(text, direction):
    """One predictable, quotable alternative per shot. No external notes go to TTS."""
    original=direction['instruction']
    if text.endswith(('？','?')):
        note='问句像在等对方回答，尾音自然轻提。'
    elif any(x in original for x in ('轻声','慢慢收','小声','放轻')):
        note='最后几个字轻轻收住，呼吸自然。'
    else:
        note='把重音落在有意思的词上，收尾放松。'
    instruction='只对身旁一个人说，句内连贯，标点处才换气。'+note
    return dict(direction, instruction=instruction, origin='retake',
                speed=round(max(.88,min(1.12,direction['speed']*.98)),3))


def options(lines):
    return [(text,alternate(text,d)) for text,d in lines]


def quote(plan, limit):
    """Bind the already printed first readings and *all* possible alternatives."""
    if type(limit)!=int or not 1<=limit<=4:
        raise ValueError('每期重配上限为 1 到 4 镜')
    alts=options(plan['lines'])
    limit=min(len(alts),limit)
    folder=plan['folder']/'retakes'
    if folder.is_symlink():
        raise ValueError('返修目录必须是本批普通目录')
    fingerprint=api._hash(['alternate-v1',plan['batch'],plan['fingerprint'],alts,limit])
    stored=None
    locked=folder/'selection.json'
    if folder.exists():
        stored=api._read(locked)
        picked=stored.get('shots')
        if (stored.get('fingerprint')!=fingerprint or not isinstance(picked,list) or
                len(picked)>limit or not all(type(i)==int and 1<=i<=len(alts) for i in picked)
                or len(set(picked))!=len(picked)
                or str(uuid.UUID(str(stored.get('session_id'))))!=stored['session_id']
                or plan['due']):
            raise ValueError('原定返修范围或批次已变化。请沿用原设置，未发送。')
    eligible=stored['shots'] if stored else range(1,len(alts)+1)
    due={}
    print('可选重配清单 · 仅限下列同稿、同音色的备选读法，每镜最多一次。')
    for i in eligible:
        digest=api._hash([fingerprint,i])
        if stored and api._load(folder,i,digest) is not None:
            print(f'已保留第 {i:02} 镜候选，不再次提交。')
            continue
        due[i]=digest
        text,d=alts[i-1]
        print(f"可重配 {i:02}  {text}  {d['speed']:.3f} 倍  {d['instruction']}")
    maximum=min(limit,len(due))
    def cost(row,extra):
        return units(row[0])+(units(row[1]['instruction']) if extra else 0)
    def total(extra):
        base=sum(cost(plan['lines'][i-1],extra) for i in plan['due'])
        optional=sorted((cost(alts[i-1],extra) for i in due),reverse=True)
        return base+sum(optional[:maximum])
    print(f"本次初配 {len(plan['due'])} 次，最多另发 {maximum} 次重配，合计最多 {maximum+len(plan['due'])} 次。未采用的已发候选也可能计费。")
    print(f'合计按每万字符 1.5 元估算，旁白至多约 {price(total(False))} 元，若指令同价合计至多约 {price(total(True))} 元。实际以火山引擎账单为准。')
    token=None
    if maximum or plan['due']:
        print('仅向 voice.cn-beijing.volces.com 提交列出的旁白、表演指令、音色、语速、会话编号、合成参数及鉴权信息。')
        token=api._hash(['voice.cn-beijing.volces.com',fingerprint,list(plan['due']),list(due),
                         maximum,'1.5',total(False),total(True)])[:24]
        print('本次清单确认码',token,flush=True)
    return dict(batch=plan['batch'],name=plan['name'],voice=plan['voice'],folder=folder,
                fingerprint=fingerprint,lines=alts,due=due,meta=stored,limit=limit,token=token)


def select(plan, ranked):
    """Persist the spending boundary before any optional request, including an empty slate."""
    if plan['meta'] is not None:
        return plan['meta']['shots']
    selected=list(dict.fromkeys(ranked))[:plan['limit']]
    if not all(i in plan['due'] for i in selected):
        raise ValueError('候选不在已授权范围内')
    try:
        plan['folder'].mkdir(exist_ok=False)
    except FileExistsError:
        raise ValueError('本批返修已启动，停止以防重复提交。') from None
    plan['meta']=dict(shots=selected,session_id=str(uuid.uuid4()),fingerprint=plan['fingerprint'])
    api._save(plan['folder']/'selection.json',plan['meta'])
    return selected


def fetch(plan,i,key):
    if i not in plan['meta']['shots']:
        raise ValueError('超出已锁定的返修范围')
    if i in plan['due']:
        if not key:raise ValueError('本次没有新的重配授权')
        return api._request(plan['folder'],i,plan,key),'api'
    entry=api._load(plan['folder'],i,api._hash([plan['fingerprint'],i]))
    if entry is None:raise ValueError('候选丢失，未自动重发')
    return entry,'batch'
