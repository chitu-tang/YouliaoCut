"""Serial Seed TTS 3.0 takes with paid-call boundaries and per-shot provenance.

The whole ordered script and performance form one context. An explicit new
batch never imports any take, even for two identical lines in the same film.
"""
from __future__ import annotations
import base64
import hashlib
import json
import re
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import doubao_api as api
from doubao_probe import ROOT, VOICES, price, read_key, units

CACHE=ROOT/'.runtime'/'doubao-directed'
MODEL='doubao-seed-tts-3.0'
PROFILE='directed-v1/zh/mp3/24000/inline-off/alignment'


def batch_name(value):
    if not isinstance(value,str) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}',value):
        raise ValueError('批次编号用 1 到 48 位英文字母、数字、下划线或短横线，以字母或数字开头')
    return value


def _hash(value):
    if not isinstance(value,bytes):
        value=json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode('utf-8')
    return hashlib.sha256(value).hexdigest()


def _read(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>48*1024*1024:
        raise ValueError('配音记录缺失或无效，已停止，防止重复计费')
    try:
        d=json.loads(path.read_bytes())
        if not isinstance(d,dict):raise ValueError()
        return d
    except (ValueError,RecursionError) as e:
        raise ValueError('配音记录损坏，请核对用量，不会重新调用') from e


def _save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        stream.write(json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8'))
    Path(stream.name).replace(path)


def _load(folder,index,digest):
    file=folder/f'{index:03}.json'
    waiting=file.with_suffix('.pending')
    if waiting.is_symlink() or waiting.exists():
        raise ValueError(f'第 {index} 镜请求状态未知或正在处理。请先核实用量，未自动重发。记录 {waiting}')
    if not file.exists() and not file.is_symlink():
        return None
    d=_read(file)
    try:
        audio=base64.b64decode(d['mp3'],validate=True)
        if (not audio or d['digest']!=digest or d['audio_sha256']!=_hash(audio) or
            not isinstance(d['alignment'],list) or not isinstance(d['created_utc'],str)
            or str(uuid.UUID(d['request_id']))!=d['request_id']):
            raise ValueError()
    except (KeyError,ValueError,TypeError,AttributeError):
        raise ValueError('批次音频损坏或身份不匹配，未重发。请检查 '+str(file)) from None
    return d


def quote(scenes,config,choice='wenrou',fresh=None,resume=None,retakes=0):
    """Read-only. No API call, cache creation, credential or synthetic fallback."""
    if fresh is not None and resume is not None:
        raise ValueError('重新配音与断点续做只能选一项')
    name,voice=VOICES[choice]
    if len(config['items'])!=len(scenes) or not scenes:
        raise ValueError('缺少逐镜配音安排')
    lines=[]
    for i,(scene,item) in enumerate(zip(scenes,config['items']),1):
        line=scene['text']
        if (not line.strip() or len(line)>220 or not line.isprintable()
                or ''.join(g['text'] for g in item['groups'])!=line):
            raise ValueError(f'第 {i} 镜口播与采用稿不符，或超过 220 个可见字符')
        lines.append((line,item['direction']))
    fingerprint=_hash([MODEL,PROFILE,voice,lines])
    named=fresh is not None or resume is not None
    batch=batch_name(fresh if fresh is not None else resume) if named else 'auto-'+fingerprint[:20]
    folder=CACHE/('batch-'+batch if named else 'plan-'+fingerprint)
    if CACHE.parent.is_symlink() or CACHE.is_symlink() or folder.is_symlink():
        raise ValueError('请使用主包内普通目录保存配音凭证')
    meta=None
    if folder.exists():
        if fresh is not None:
            raise ValueError('此批次已开始，未复用也未重发。续做用 --resume-batch '+batch+'，整期重配请换新编号。')
        meta=_read(folder/'manifest.json')
        if (meta.get('fingerprint')!=fingerprint or meta.get('batch')!=batch
            or not isinstance(meta.get('session_id'),str)
            or str(uuid.UUID(meta['session_id']))!=meta['session_id']):
            raise ValueError('批次对应的稿件、音色、表演或记录已变化，未发送。')
    elif resume is not None:
        raise ValueError('找不到要续做的批次，未发送。请核对原主包和编号。')
    print('豆包语音 3.0 · '+name+' · 连续讲述 · 批次 '+batch,flush=True)
    due={}
    if fresh is not None:print('整期新配，同一批次逐镜请求，不使用往期录音。')
    if resume is not None:print('只续做本批次，已完成的镜头不会再次计费。')
    for i,(text,direction) in enumerate(lines,1):
        digest=_hash([batch,fingerprint,i])
        if meta and _load(folder,i,digest) is not None:
            print(f'本批已完成 {i:02} 镜')
            continue
        due[i]=digest
        print(f'待发第 {i:02} 镜  {text}')
        print(f"    {direction['emotion']}  {direction['speed']:.2f} 倍  {direction['instruction']}")
    n=sum(units(lines[i-1][0]) for i in due)
    extras=sum(units(lines[i-1][1]['instruction']) for i in due)
    print(f'共 {len(lines)} 镜，复用 {len(lines)-len(due)} 镜。待发 {len(due)} 次，旁白约 {n} 个计费字符。')
    token=None
    if due and not retakes:
        print(f'按每万字符 1.5 元估算，旁白约 {price(n)} 元。若表演指令也按同价计入，合计约 {price(n+extras)} 元。实际以火山引擎账单为准。')
        print('仅向 voice.cn-beijing.volces.com 提交上述旁白、表演指令、音色、语速、会话编号、合成参数及鉴权信息。')
        token=_hash(['voice.cn-beijing.volces.com',batch,fingerprint,list(due),'1.5',n,extras])[:24]
        print('本次清单确认码',token,flush=True)
    plan=dict(batch=batch,folder=folder,meta=meta,fingerprint=fingerprint,lines=lines,
              due=due,token=token,voice=voice,name=name)
    if retakes:
        import retake
        plan['alternates']=retake.quote(plan,retakes)
        plan['token']=plan['alternates']['token']
    return plan


def _request(folder,i,plan,key):
    digest=plan['due'][i]
    file=folder/f'{i:03}.json'
    pending=file.with_suffix('.pending')
    request_id=str(uuid.uuid4())
    try:
        with pending.open('x',encoding='utf-8') as f:
            f.write('请在控制台确认调用结果，状态不明不要重发。客户端请求编号 '+request_id)
    except FileExistsError:
        raise ValueError('另一请求正在处理或状态未知，请先核实用量。') from None
    if file.exists() or file.is_symlink():
        pending.unlink()
        raise ValueError('另一进程已完成这条配音，当前请求已停止。')
    text,direction=plan['lines'][i-1]
    try:
        audio,alignment=api.synthesize(text,plan['voice'],key,direction=direction,
            session_id=plan['meta']['session_id'],request_id=request_id)
    except api.SeedError as exc:
        if getattr(exc,'status',None) in (400,401,402,403,404,429):
            pending.unlink()
        raise
    entry=dict(digest=digest,request_id=request_id,created_utc=datetime.now(timezone.utc).isoformat(),
               mp3=base64.b64encode(audio).decode(),audio_sha256=_hash(audio),alignment=alignment)
    _save(file,entry)
    pending.unlink()
    print(f"第 {i:02} 镜  API 新录音已保存  {entry['audio_sha256'][:12]}",flush=True)
    return entry


def prepare(scenes,out,fps,config,choice='wenrou',approval=None,credential=None,fresh=None,resume=None,listener=None):
    import dubbing
    import doubao_timing
    plan=quote(scenes,config,choice,fresh,resume,listener.limit if listener else 0)
    key=None
    if plan['token'] is not None:
        if approval is not None:
            if approval!=plan['token']:raise ValueError('清单确认码不匹配，未发送，请重新核价。')
        elif not sys.stdin.isatty():
            raise ValueError('未提交配音。请在本机核对费用并确认，或对已授权清单使用 --approve-doubao。')
        elif input('接受本次发送范围及费用，输入 YES 回车。直接回车取消。\n').strip()!='YES':
            raise ValueError('取消配音，未发送。')
        key=credential.strip() if credential else read_key()
        api.validate_key(key)
    folder=plan['folder']
    if plan['meta'] is None:
        try:folder.mkdir(parents=True,exist_ok=False)
        except FileExistsError:raise ValueError('批次已在其他窗口开始，请核对进度，未重复发送。') from None
        plan['meta']=dict(fingerprint=plan['fingerprint'],batch=plan['batch'],session_id=str(uuid.uuid4()))
        _save(folder/'manifest.json',plan['meta'])
    def perform(item):
        i=next(sequence)
        text,direction=plan['lines'][i-1]
        if text!=''.join(g['text'] for g in item['groups']) or item['direction']!=direction:
            raise ValueError('已确认的口播发生变化，未发送。')
        if i in plan['due']:
            entry=_request(folder,i,plan,key)
            source='api'
        else:
            if fresh is not None:raise ValueError('新配批次不得读取旧音频')
            entry=_load(folder,i,_hash([plan['batch'],plan['fingerprint'],i]))
            if entry is None:raise ValueError('已核对的音频记录发生变化，停止以免重复计费。')
            source='batch' if resume else 'cache'
        if listener:return listener.decode(item,plan,entry,source)
        take,delivery=doubao_timing.perform(base64.b64decode(entry['mp3'],validate=True),
                                           entry['alignment'],item,plan['name'],plan['voice'])
        delivery.update(style='情绪导演',reason=direction['instruction'],
            take=dict(source=source,batch=plan['batch'],model=MODEL,voice_id=plan['voice'],
                      **{k:entry[k] for k in ('request_id','audio_sha256','created_utc')}))
        delivery['phrases'][0].update(tone=direction['emotion'],speed=direction['speed'])
        return take,delivery
    sequence=iter(range(1,len(scenes)+1))
    try:
        if listener:
            primary=[perform(item) for item in config['items']]
            return listener.finish(scenes,out,fps,config,primary,plan.get('alternates'),key)
        return dubbing.prepare(scenes,out,fps,config,performer=perform)
    finally:
        key=None
