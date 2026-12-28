"""A private, append-only store of portable vector drawings. No media or scripts."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from itertools import islice
import json
import math
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

import diagram

ROOT = Path(__file__).resolve().parent / '我的组件库'
MAX_BYTES = 96 * 1024
MAX_ITEMS = 512
MAX_NODES = 150
MAX_DEPTH = 4
MAX_RADIUS = 960
_HEX = re.compile(r'[0-9a-f]{64}')
_LABEL = re.compile(r'[一-鿿A-Za-z0-9][一-鿿A-Za-z0-9 -]{0,23}')
_FIELDS = {'id', 'name', 'tags', 'nodes', 'origin'}


def _encode(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError('组件只能包含有限的 JSON 图形数据') from exc


def check_labels(name, tags):
    if not isinstance(tags, list) or len(tags) > 12:
        raise ValueError('每个组件最多 12 个同义词，填字符串数组')
    for text in [name, *tags]:
        if (not isinstance(text, str) or not _LABEL.fullmatch(text)
                or text.strip() != text or re.search(r'\d{5}', text)
                or not re.search('[一-鿿A-Za-z]', text)):
            raise ValueError('组件名和同义词限 1 到 24 个常用汉字、字母、数字、内部空格或短横线，请只写通用物件名')


def radius(nodes):
    """Bound all local positions around (0,0), allowing for rotation and growth."""
    result = 0
    for item in nodes:
        x, y = item.get('x', 0), item.get('y', 0)
        displacement = max(math.hypot(x, y), math.hypot(x+item.get('dx', 0), y+item.get('dy', 0)))
        scale = item.get('scale', 1) * max(1, item.get('grow', 1))
        op = item['op']
        if op == 'group':
            extent = radius(item['children'])
        elif 'points' in item:
            extent = max(math.hypot(*pt) for pt in item['points'])
        elif 'r' in item:
            extent = item['r']
        else:
            extent = math.hypot(item['w'], item['h']) / 2
        if op != 'group':
            extent += item.get('width', 8) * (2 if op == 'arrow' else 1)
        result = max(result, displacement + scale * extent)
    return result


def _validate(nodes):
    count = 0

    def walk(items, depth):
        nonlocal count
        if not isinstance(items, list) or not items or depth > MAX_DEPTH:
            raise ValueError('组件需要非空图形数组，展开后最多 4 层')
        count += len(items)
        if count > MAX_NODES:
            raise ValueError('组件展开后最多 150 个图元')
        for node in items:
            if not isinstance(node, dict) or node.get('op') in ('text', 'tag', 'use'):
                raise ValueError('组件请用已展开的纯图形，不保存文字、标签或外部引用')
            if 'motion' in node:
                raise ValueError('镜头动作 motion 请放在 use 上，组件只保存独立原画')
            if node.get('op') == 'group':
                walk(node.get('children'), depth+1)

    walk(nodes, 1)
    # Symbols use local coordinates and can omit x and y at their root.
    diagram.validate({'draw': [dict(op='group', children=nodes)]})
    if radius(nodes) > MAX_RADIUS:
        raise ValueError('组件请围绕原点绘制，含运动、缩放的估计半径不超过 960 像素')


def fingerprint(nodes):
    """Match on drawing content alone. Name, aliases and source film may differ."""
    raw = _encode(nodes)
    if len(raw) > MAX_BYTES:
        raise ValueError('单个组件最多 96 KiB')
    _validate(nodes)
    return hashlib.sha256(raw).hexdigest()


def make(name, tags, nodes, origin):
    check_labels(name, tags)
    if not isinstance(origin, str) or not _HEX.fullmatch(origin):
        raise ValueError('组件来源需要成片的完整 SHA-256 指纹')
    obj = dict(id=fingerprint(nodes), name=name, tags=tags, nodes=nodes, origin=origin)
    packed = _encode(obj)
    if len(packed) > MAX_BYTES:
        raise ValueError('单个组件最多 96 KiB')
    return json.loads(packed)


def _record(item):
    if not isinstance(item, dict) or item.keys() != _FIELDS:
        raise ValueError('组件记录字段不完整或有多余字段')
    obj = make(item['name'], item['tags'], item['nodes'], item['origin'])
    if obj['id'] != item['id']:
        raise ValueError('组件指纹不符')
    return obj


def _unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('组件有重复字段')
    return fields


@contextmanager
def _directory(root, write=False):
    """Pin the actual directory so moving it cannot redirect later operations."""
    path = ROOT if root is None else Path(root)
    if write:
        path.mkdir(mode=0o700, exist_ok=True)
    if not stat.S_ISDIR(path.lstat().st_mode) or getattr(path, 'is_junction', lambda: False)():
        raise OSError('需要普通文件夹')
    if os.name == 'nt':
        # Windows has no dir_fd API. Never derive any path from a user label.
        yield path, None
    else:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield Path('.'), fd
        finally:
            os.close(fd)


def _names(base, fd, warnings):
    files = set()
    ignored = 0
    with os.scandir(fd if fd is not None else base) as entries:
        for n, entry in enumerate(entries):
            if n >= 4 * MAX_ITEMS:
                raise OSError('目录内无关文件过多')
            name = entry.name
            if not name.endswith('.json'):
                continue
            if not _HEX.fullmatch(name[:-5]):
                ignored += 1
            else:
                files.add(name)
    if ignored:
        warnings.append(f'组件库中跳过 {ignored} 个文件名不符的 JSON 文件')
    return files


def _load(base, fd, name):
    path = base / name
    before = os.stat(path, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
        raise ValueError('需要小于限额的普通文件')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags | getattr(os, 'O_BINARY', 0), dir_fd=fd), 'rb') as src:
        after = os.fstat(src.fileno())
        if not stat.S_ISREG(after.st_mode) or not os.path.samestat(before, after):
            raise ValueError('组件文件已改变')
        data = src.read(MAX_BYTES+1)
    if len(data) > MAX_BYTES:
        raise ValueError('超过单件容量')
    obj = _record(json.loads(data.decode('utf-8'), object_pairs_hook=_unique))
    if obj['id'] + '.json' != name:
        raise ValueError('组件文件名不符')
    return obj


def read(root=None):
    """Read without creating a directory or following links. Isolate bad entries."""
    records, warnings = [], []
    try:
        with _directory(root) as (base, fd):
            files = _names(base, fd, warnings)
            if len(files) > MAX_ITEMS:
                warnings.append(f'组件库超出上限，仅读取前 {MAX_ITEMS} 件')
            for name in sorted(files)[:MAX_ITEMS]:
                try:
                    records.append(_load(base, fd, name))
                except (OSError, ValueError, RecursionError, OverflowError):
                    warnings.append(f'跳过损坏、过大或不支持的组件 {name[:12]}')
    except FileNotFoundError:
        pass
    except OSError:
        warnings.append('本地组件库无法读取，请检查文件夹、权限和文件数量')
    return records, warnings


def _publish(base, fd, name, payload):
    # A completed private file becomes visible in one no-clobber operation.
    tmp = base / ('.pending-' + uuid4().hex)
    dst = base / name
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
    handle = os.open(tmp, flags, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        if os.name == 'nt':
            os.rename(tmp, dst)  # Windows refuses to overwrite an existing path.
            return
        os.link(tmp, dst, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        try:
            os.unlink(tmp, dir_fd=fd)
        except FileNotFoundError:
            pass


def add(records, root=None):
    """First writer wins, including the original film fingerprint and aliases."""
    added, warnings = [], []
    pending = {}
    for i, item in enumerate(islice(records, MAX_ITEMS+1)):
        if i >= MAX_ITEMS:
            warnings.append('本次候选数量超过组件库上限，后续条目已跳过')
            break
        try:
            obj = _record(item)
            pending.setdefault(obj['id'], _encode(obj))
        except (ValueError, RecursionError, OverflowError):
            warnings.append(f'第 {i+1} 件组件无效，未保存')
    if not pending:
        return added, warnings
    try:
        with _directory(root, write=True) as (base, fd):
            files = _names(base, fd, warnings)
            for key, raw in pending.items():
                name = key + '.json'
                if name not in files and len(files) >= MAX_ITEMS:
                    warnings.append('本地组件库已满，保留原文件，未继续添加')
                    break
                try:
                    try:
                        _publish(base, fd, name, raw)
                    except FileExistsError:
                        # Preserve the first version. A corrupt collision is reported.
                        _load(base, fd, name)
                        continue
                    files.add(name)
                    added.append(key)
                except (OSError, ValueError, RecursionError, OverflowError):
                    warnings.append(f'组件 {key[:12]} 写入失败或已有同名异常文件，原文件已保留')
    except OSError:
        warnings.append('本地组件库无法写入，请检查文件夹、权限和文件数量')
    return added, warnings
