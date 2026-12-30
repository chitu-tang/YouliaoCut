"""One approved, continuous Seed TTS 3.0 performance per story.

The service sees the complete spoken copy and a single performance direction.
Picture edits and caption boundaries stay local. Successful and uncertain
requests are never automatically repeated, including after a failed render.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import sys
import uuid

import doubao_api as api
from doubao_directed import MODEL, _hash, _load, _read, _save, batch_name
from doubao_probe import ROOT, VOICES, price, read_key, units

CACHE = ROOT / '.runtime' / 'doubao-story'
PROFILE = 'story-v1/zh/mp3/24000/inline-off/alignment'
MAX_CHARS = 450


def _check_folder(folder):
    if CACHE.parent.is_symlink() or CACHE.is_symlink() or folder.is_symlink():
        raise ValueError('请在主包内的普通目录保存整篇配音凭证。')


def _plan(text, direction, choice, fresh, resume):
    if fresh is not None and resume is not None:
        raise ValueError('重新配音与断点续做只能选一项。')
    if choice not in VOICES:
        raise ValueError('请选择随包支持的豆包 3.0 音色。')
    name, voice = VOICES[choice]
    if not text.strip() or not text.isprintable() or len(text) > MAX_CHARS:
        raise ValueError(f'整篇连读限 1 到 {MAX_CHARS} 个单行可显示字符，请先精简口播。不会自动分批提交。')
    instruction = direction.get('instruction')
    speed = direction.get('speed')
    if (not isinstance(instruction, str) or not instruction.strip() or not instruction.isprintable()
            or len(instruction) > 100 or type(speed) not in (float, int) or not .88 <= speed <= 1.12):
        raise ValueError('整篇表演指令需为 1 到 100 个单行可显示字符，语速为 0.88 到 1.12 倍。')
    direction = dict(instruction=instruction, speed=float(speed))
    # A new picture edit of identical audio must not create another charge.
    fingerprint = _hash([MODEL, PROFILE, voice, text, direction])
    named = fresh is not None or resume is not None
    batch = batch_name(fresh if fresh is not None else resume) if named else 'auto-' + fingerprint[:20]
    folder = CACHE / ('batch-' + batch if named else 'plan-' + fingerprint)
    _check_folder(folder)
    digest = _hash([batch, fingerprint, 1])
    meta = None
    if folder.exists():
        if fresh is not None:
            raise ValueError('此批次已开始，未复用也未重发。续做用 --resume-batch ' + batch + '，整篇新配请换新编号。')
        pending = folder / '001.pending'
        if pending.is_symlink() or pending.exists():
            raise ValueError(f'整篇请求状态未知或正在处理，请先核实用量，未重发。记录 {pending}')
        meta = _read(folder / 'manifest.json')
        if (meta.get('fingerprint') != fingerprint or meta.get('batch') != batch
                or meta.get('profile') != PROFILE or meta.get('model') != MODEL
                or meta.get('voice_id') != voice):
            raise ValueError('整篇稿件、音色、表演或批次记录已变化，未发送。')
        entry = _load(folder, 1, digest)
        if meta.get('state') == 'complete':
            if (not entry or entry['request_id'] != meta.get('request_id')
                    or entry['audio_sha256'] != meta.get('audio_sha256')):
                raise ValueError('整篇录音缺失或凭证不符，已停止，防止重复计费。')
        elif entry or meta.get('state') != 'rejected':
            raise ValueError('整篇请求状态未知，请先核实用量，未重发。')
    elif resume is not None:
        raise ValueError('未找到本次整篇连读批次，请检查原主包和批次名。')

    due = {} if meta and meta['state'] == 'complete' else {1: digest}
    n, extras = (units(text), units(instruction)) if due else (0, 0)
    token = None
    if due:
        # Re-approval after an explicit rejection must describe that attempt.
        token = _hash([api._HOST, batch, fingerprint, named, meta, 1, n, extras,
                       price(n), price(n + extras)])[:24]
    return dict(name=name, voice=voice, choice=choice, direction=direction, text=text,
                folder=folder, batch=batch, fresh=fresh, resume=resume, fingerprint=fingerprint,
                digest=digest, meta=meta, due=due, token=token, units=n, extra_units=extras)


def quote(scenes, config, choice='wenrou', fresh=None, resume=None):
    """Display the exact transmission scope. No secret, network or file writes."""
    items = config.get('items', [])
    direction = config.get('story_direction')
    if not scenes or len(items) != len(scenes) or not isinstance(direction, dict):
        raise ValueError('缺少整篇表演指令或逐镜口播安排。')
    lines = []
    for i, (scene, item) in enumerate(zip(scenes, items), 1):
        line = scene.get('text')
        if (not isinstance(line, str) or not line.strip()
                or ''.join(g['text'] for g in item['groups']) != line):
            raise ValueError(f'第 {i} 镜口播为空或与采用稿不符，未发送。')
        lines.append(line)
    plan = _plan(''.join(lines), direction, choice, fresh, resume)
    print(f"豆包语音 3.0 · {plan['name']} · 整篇连读 · 批次 {plan['batch']}")
    if not plan['due']:
        source = '本批次' if resume else '整篇缓存'
        print(f'复用{source}的 1 条完整录音，待发 0 次。需要全新配音时请用 --fresh-batch 加未用过的编号。')
        return plan
    print(f'共 {len(lines)} 镜，整篇新配，待发 1 次，不复用旧录音，不逐镜重配。')
    print('完整旁白', plan['text'])
    print(f"整篇表演  {plan['direction']['speed']:g} 倍  {plan['direction']['instruction']}")
    n, extras = plan['units'], plan['extra_units']
    print(f'旁白约 {n} 个计费字符，按每万字符 1.5 元估算 {price(n)} 元。'
          f'若表演指令的 {extras} 个计费字符也按同价计入，合计约 {price(n + extras)} 元。以火山引擎账单为准。')
    print(f'仅向 {api._HOST} 提交上述旁白、表演指令、音色、语速、会话编号、合成参数及鉴权信息。')
    print('本次清单确认码', plan['token'], flush=True)
    return plan


def _request(plan, key):
    folder = plan['folder']
    _check_folder(folder)
    if plan['meta'] is None:
        try:
            folder.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            raise ValueError('本批已在其他窗口开始，请核对进度，未重复发送。') from None
    pending = folder / '001.pending'
    request_id = str(uuid.uuid4())
    try:
        with pending.open('x', encoding='utf-8') as stream:
            stream.write('请在控制台确认调用结果，状态不明不要重发。客户端请求编号 ' + request_id)
    except FileExistsError:
        raise ValueError('整篇请求正在处理或状态未知，请先核实用量。') from None
    manifest = folder / 'manifest.json'
    file = folder / '001.json'
    # The previous rejection may have been resolved in a second terminal.
    if (file.exists() or file.is_symlink() or
            (plan['meta'] is not None and _read(manifest) != plan['meta'])):
        pending.unlink()
        raise ValueError('批次状态已变化，请重新核对，未重复发送。')
    meta = dict(state='pending', batch=plan['batch'], fingerprint=plan['fingerprint'],
                model=MODEL, profile=PROFILE, voice_id=plan['voice'], request_id=request_id,
                session_id=str(uuid.uuid4()))
    _save(manifest, meta)
    try:
        audio, alignment = api.synthesize(plan['text'], plan['voice'], key,
                                          direction=plan['direction'], request_id=request_id,
                                          session_id=meta['session_id'])
    except api.SeedError as exc:
        if getattr(exc, 'status', None) in (400, 401, 402, 403, 404, 429):
            _save(manifest, dict(meta, state='rejected'))
            pending.unlink()
        raise
    entry = dict(digest=plan['digest'], request_id=request_id,
                 created_utc=datetime.now(timezone.utc).isoformat(),
                 mp3=base64.b64encode(audio).decode('ascii'), audio_sha256=_hash(audio),
                 alignment=alignment)
    _save(file, entry)
    _save(manifest, dict(meta, state='complete', audio_sha256=entry['audio_sha256']))
    pending.unlink()
    print('整篇 API 新录音已保存', entry['audio_sha256'][:12], flush=True)
    return entry


def obtain(plan, approval=None, credential=None):
    """Return a single raw response and its receipt. Never fall back to another voice."""
    checked = _plan(plan['text'], plan['direction'], plan['choice'], plan['fresh'], plan['resume'])
    if checked != plan:
        raise ValueError('已核对的清单或批次状态发生变化，请重新核价，未发送。')
    plan = checked
    if plan['due']:
        if approval is not None:
            if approval != plan['token']:
                raise ValueError('清单确认码不匹配，未发送，请重新核价。')
        elif not sys.stdin.isatty():
            raise ValueError('未提交配音。请在本机终端核对费用并确认，或对已授权清单使用 --approve-doubao。')
        elif input('接受这次整篇合成的发送范围和费用，请输入 YES 回车。直接回车取消。\n').strip() != 'YES':
            raise ValueError('已取消整篇合成，未发送。')
        key = credential.strip() if credential is not None else read_key()
        api.validate_key(key)
        try:
            entry = _request(plan, key)
        finally:
            key = None
        source = 'api'
    else:
        entry = _load(plan['folder'], 1, plan['digest'])
        if (not entry or entry['request_id'] != plan['meta']['request_id']
                or entry['audio_sha256'] != plan['meta']['audio_sha256']):
            raise ValueError('已核对的录音发生变化，停止以免重复计费。')
        source = 'batch' if plan['resume'] else 'cache'
    take = dict(source=source, batch=plan['batch'], model=MODEL, voice_id=plan['voice'],
                **{k: entry[k] for k in ('request_id', 'audio_sha256', 'created_utc')})
    return entry, take
