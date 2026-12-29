"""User-selected flat directory only. Assets and their clearance travel separately from scripts."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import unicodedata

from media_render import IMAGES, VIDEOS, inspect_asset

LABELS = dict(footage='实拍', photo='照片', screen='录屏或截图', ai_image='AI 插画', ai_video='AI 视频')
LIMIT = 250


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def phrase(v, size=180):
    if not isinstance(v, str) or not v.strip() or len(v) > size or any(
            unicodedata.category(c) in ('Cc', 'Cf', 'Cs') for c in v):
        raise ValueError('需要简短、非空的单行文字')
    return v.strip()


def terms(values):
    if not isinstance(values, list) or len(values) > 32:
        raise ValueError('关键词须为最多 32 项的列表')
    return list(dict.fromkeys(phrase(x, 48) for x in values))


def position(v):
    if not isinstance(v, list) or len(v) != 2 or any(
            type(x) not in (float, int) or not 0 <= x <= 1 for x in v):
        raise ValueError('焦点 focus 是两个 0 到 1 的数')
    return v


def record(p, own):
    side = p.with_name(p.name+'.json')
    if side.is_symlink() or p.is_symlink() or not p.is_file():
        raise ValueError('只允许目录内的普通文件')
    if side.exists():
        if not side.is_file() or side.stat().st_size > 65536:
            raise ValueError('素材说明须为不超过 64 KiB 的普通文件')
        meta = json.loads(side.read_text(encoding='utf-8-sig'))
        if not isinstance(meta, dict) or meta.get('reviewed') is not True:
            raise ValueError('尚未确认授权和画面，跳过')
    elif own:
        tags = [t for t in re.split(r'[\s_，、,-]+', p.stem) if t]
        kind = 'screen' if re.search('录屏|截图', p.stem) else (
            'photo' if p.suffix.lower() in IMAGES else 'footage')
        meta = dict(kind=kind, title=p.stem, tags=tags, source='本人提供', author='本人',
                    license='本人声明为已核权的自有素材')
    else:
        raise ValueError('缺少授权说明，跳过')
    info = {k: phrase(meta.get(k), 1024) for k in ('source','author','license')}
    if re.search(r'\b(?:nc|nd)\b|禁止改编|非商用|未知|待确认|未核实|^unknown$', info['license'], re.I):
        raise ValueError('本流程不采用含限制或未确定的许可')
    for k in ('license_url','credit','original_title','original_source','changes','attribution'):
        if meta.get(k):
            info[k] = phrase(meta[k], 2048)
    kind = phrase(meta.get('kind'))
    if kind not in LABELS:
        raise ValueError('类型应为 '+'、'.join(LABELS))
    start = meta.get('in', 0)
    stats = inspect_asset(p, kind, start)
    sha = digest(p)
    if side.exists() and sha != meta.get('sha256'):
        raise ValueError('缺少 sha256 或素材已变化，需重新核对')
    return dict(info, **stats, sha256=sha, kind=kind, name=p.name, title=phrase(meta.get('title')),
                tags=terms(meta.get('tags')), focus=position(meta.get('focus',[.5,.5])), start=start)


def scan(folder, own=False):
    if folder is None:
        return [], []
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('请用 --media 指定普通素材文件夹')
    files = []
    for p in folder.iterdir():
        if not p.name.startswith('.') and p.suffix.lower() in IMAGES | VIDEOS:
            files.append(p)
            if len(files) > LIMIT:
                raise ValueError('请单独整理一个不超过 250 件候选素材的目录')
    assets, rejected, seen = [], [], set()
    for p in sorted(files):
        try:
            item = record(p, own)
            if item['sha256'] in seen:
                raise ValueError('同内容已入选候选库')
            seen.add(item['sha256'])
            assets.append(item)
        except (ValueError, OSError, OverflowError, RecursionError) as exc:
            rejected.append(dict(name=p.name, reason=str(exc)))
    return assets, rejected
