"""Opt-in, one take per selected shot. No network during planning or revisits."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import doubao_api as api
from doubao_probe import VOICES, ROOT, read_key, units, price

CACHE = ROOT / '.runtime' / 'doubao-cache'
# Bump this when changing any synthesis parameter, independently of app releases.
PROFILE = 'doubao-seed-tts-3.0/auto/mp3/24000/alignment-v1'


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _address(text, voice):
    return _hash(json.dumps([PROFILE,voice,text],ensure_ascii=False).encode())


def _paths(digest):
    return CACHE/(digest+'.json'), CACHE/(digest+'.pending')


def _load(digest):
    path, pending = _paths(digest)
    if path.is_file():
        try:
            if path.stat().st_size > 48*1024*1024:
                raise ValueError()
            entry=json.loads(path.read_bytes())
            audio=base64.b64decode(entry['mp3'],validate=True)
            if (not audio or entry['audio_sha256']!=_hash(audio) or entry['id']!=digest
                    or not isinstance(entry['alignment'],list)):
                raise ValueError()
            return audio,entry['alignment']
        except (ValueError,KeyError,TypeError,RecursionError) as exc:
            raise ValueError('豆包缓存损坏，已停止以免重复计费。请检查 '+str(path)) from exc
    if path.exists() or pending.exists():
        raise ValueError('已有豆包请求正在处理或状态未知。请先核实用量，未重发。记录 '+str(pending))
    return None


def _save(path, digest, audio, alignment):
    entry = dict(id=digest, audio_sha256=_hash(audio),
                 mp3=base64.b64encode(audio).decode(), alignment=alignment)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(json.dumps(entry,ensure_ascii=False,allow_nan=False).encode())
    Path(f.name).replace(path)


def quote(scenes, choice='wenrou'):
    """Dry run. Only price unique *missing* lines from the actual selected cut."""
    name, voice=VOICES[choice]
    due={}
    print(f'豆包语音 3.0 · {name} · 按整镜自然连读。不会套用本地音色、读音替换和句内变调。')
    for i,s in enumerate(scenes,1):
        line=s['text']
        if not line.strip() or len(line)>220 or not line.isprintable():
            raise ValueError(f'第 {i} 镜需要 1 到 220 个可显示的单行字符')
        digest=_address(line, voice)
        if digest not in due and _load(digest) is None:
            due[digest]=line
            print(f'待发第 {i:02d} 镜  {line}')
    n=sum(units(line) for line in due.values())
    print(f'共 {len(scenes)} 镜，复用 {len(scenes)-len(due)} 镜。待发 {len(due)} 次，约 {n} 个计费字符。')
    token=None
    if due:
        print(f'火山引擎豆包语音，按 1.5 元/万字符估算 {price(n)} 元。免费额度用尽可能扣费，以实际账单为准。')
        print('仅向 voice.cn-beijing.volces.com 提交上述待发旁白、合成参数和鉴权信息。请勿提交私密材料。')
        token=_hash(('voice.cn-beijing.volces.com|1.5|'+str(n)+'|'+'|'.join(due)).encode())[:24]
        print('本次清单确认码',token)
    return due,token


def _fetch(digest,line,voice,key):
    path,pending=_paths(digest)
    CACHE.mkdir(parents=True,exist_ok=True)
    # Create before POST. Losing power after submission cannot silently incur a retry.
    try:
        with pending.open('x',encoding='utf-8') as f:
            f.write('已准备提交一次豆包语音请求，请在控制台核对结果和用量。')
    except FileExistsError:
        raise ValueError('另一个同稿请求尚未完成，已暂停。') from None
    if path.exists():
        pending.unlink()
        return _load(digest)
    try:
        audio,alignment=api.synthesize(line,voice,key)
    except api.SeedError as exc:
        # No automatic retries. Explicit rejections can be re-authorised later.
        if getattr(exc,'status',None) in (400,401,402,403,404,429):
            pending.unlink()
        raise
    _save(path,digest,audio,alignment)
    pending.unlink()
    return audio,alignment


def prepare(scenes,out,fps,config,choice='wenrou',approval=None,credential=None):
    import dubbing
    import doubao_timing
    name,voice=VOICES[choice]
    due,token=quote(scenes,choice)
    key=None
    if due:
        if approval is not None:
            if approval!=token:
                raise ValueError('豆包确认码与当前待发清单不符。请重新 --check 核对文字、音色和费用。')
        elif not sys.stdin.isatty():
            raise ValueError('未联网。请在本机交互终端确认，或在得到本次清单授权后使用 --approve-doubao。')
        elif input('接受上述发送范围和费用，输入 YES 后回车。直接回车退出。\n').strip()!='YES':
            raise ValueError('已取消，未提交合成。')
        key=credential.strip() if credential else read_key()
        api.validate_key(key)
    def perform(item):
        line=''.join(g['text'] for g in item['groups'])
        digest=_address(line,voice)
        data=_load(digest)
        if data is None:
            if not key or due.pop(digest,None)!=line:
                raise ValueError('配音内容或缓存已改变，未提交，请重新检查。')
            data=_fetch(digest,line,voice,key)
        return doubao_timing.perform(*data,item,name,voice)

    try:
        return dubbing.prepare(scenes,out,fps,config,performer=perform)
    finally:
        key=None
