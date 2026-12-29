"""Explicit Commons search and import. No account, story or credentials required."""
from __future__ import annotations

import argparse
import hashlib
import http.client
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.parse import quote, unquote, urlencode, urlsplit

import runtime_env

API = 'commons.wikimedia.org'
HOST = 'upload.wikimedia.org'
AGENT = 'YouliaoCut/0.11 (https://github.com/chitu-tang/YouliaoCut)'
MAX_META = 2 * 1024**2
MAX_FILE = 100 * 1024**2
MAX_PIXELS = 36_000_000
FORMATS = {'image/jpeg': ('photo', 'jpg', 'mjpeg'), 'image/png': ('photo', 'png', 'png_pipe'),
           'video/webm': ('footage', 'mp4', 'matroska'), 'video/ogg': ('footage', 'mp4', 'ogg')}


def request(host, path, limit, dest=None):
    # Fixed HTTPS endpoints. No redirects, browser state, .netrc or proxy credentials.
    if host not in (API, HOST):
        raise ValueError('只接受 Wikimedia 站点。')
    conn = http.client.HTTPSConnection(host, timeout=25)
    try:
        conn.request('GET', path, headers={'User-Agent': AGENT})
        r = conn.getresponse()
        if r.status != 200:
            raise ValueError(f'Wikimedia 返回 HTTP {r.status}。没有跟随跳转，请稍后再试。')
        if r.length is not None and r.length > limit:
            raise ValueError('文件超过大小限制。')
        if dest is None:
            body = r.read(limit + 1)
            if len(body) > limit:
                raise ValueError('元数据过大。')
            return json.loads(body)
        sha = hashlib.sha1(usedforsecurity=False)  # Commons' per-revision checksum
        end = time.monotonic() + 180
        remaining = limit
        with dest.open('xb') as output:
            while True:
                block = r.read(min(remaining + 1, 256 * 1024))
                if not block:
                    break
                remaining -= len(block)
                if remaining < 0 or time.monotonic() > end:
                    raise ValueError('下载超时或文件过大。')
                output.write(block)
                sha.update(block)
        if remaining:
            raise ValueError('文件不完整。')
        return sha.hexdigest()
    finally:
        conn.close()


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words = []

    def handle_data(self, data):
        self.words.append(data)


def clean(value):
    if not isinstance(value, str):
        return ''
    parser = Plain()
    parser.feed(value)
    parser.close()
    text = ' '.join(' '.join(parser.words).split())
    return ''.join(c for c in text if c.isprintable()).strip()


def check_name(name):
    if (not isinstance(name, str) or not 1 <= len(name) <= 180 or not name.isprintable()
            or re.search(r'[|:#?<>/\\\[\]{}]', name) or name.startswith('.')
            or not re.search(r'\.(?:jpe?g|png|webm|og[vg])$', name, re.I)):
        raise ValueError('请输入单个 Commons 文件名，带 jpg、jpeg、png、webm、ogg 或 ogv 后缀。')
    return name


def candidate(page):
    """Only unambiguous license labels. These are review leads, not legal clearance."""
    if not isinstance(page, dict) or page.get('ns') != 6 or not page.get('imageinfo'):
        return None
    info = page['imageinfo'][0]
    mime = info.get('mime')
    if mime not in FORMATS or not str(page.get('title')).startswith('File:'):
        return None
    try:
        name = check_name(page['title'][5:])
    except ValueError:
        return None
    width, height, size = (info[k] for k in ('width', 'height', 'size'))
    if (not all(type(v) is int and v > 0 for v in (width, height, size))
            or size > (64 << 20 if mime.startswith('image/') else MAX_FILE)
            or width * height > MAX_PIXELS or min(width, height) < 2 or max(width, height) > 8192
            or not re.fullmatch('[0-9a-f]{40}', info.get('sha1', ''))):
        return None
    url = urlsplit(info['url'])
    if (url.scheme != 'https' or url.netloc != HOST or url.fragment or not url.path.isascii()
            or not re.fullmatch('/wikipedia/commons/[a-f0-9]/[a-f0-9]{2}/[^/]+', url.path)
            or unquote(url.path.rsplit('/', 1)[1]) != name.replace(' ', '_')):
        return None
    meta = info['extmetadata']

    def field(key):
        return clean(meta.get(key, {}).get('value', ''))

    label = field('LicenseShortName')
    if field('Restrictions') or not re.fullmatch(r'Public domain|CC0(?: 1\.0)?|CC BY(?:-SA)? (?:1\.0|2\.0|2\.5|3\.0|4\.0)', label):
        return None
    author = field('Attribution') or field('Artist')
    if len(author) > 1024 or len(field('Credit')) > 2048:
        return None
    license_url = field('LicenseUrl')
    if label.startswith('CC BY'):
        code = 'by-sa' if '-SA' in label else 'by'
        start = f'/licenses/{code}/{label.split()[-1]}/'
        link = urlsplit(license_url)
        if (not author or 'no machine-readable author' in author.lower()
                or link.scheme not in ('http', 'https') or link.netloc != 'creativecommons.org'
                or not re.fullmatch(re.escape(start.rstrip('/')) + r'(?:/[a-z]{2})?/?', link.path)):
            return None
        license_url = 'https://creativecommons.org'+link.path
    else:
        license_url = 'https://creativecommons.org/publicdomain/zero/1.0/' if label.startswith('CC0') else ''
    source = 'https://commons.wikimedia.org/wiki/File:' + quote(name.replace(' ', '_'), safe='')
    if len(source) > 1024:
        return None
    return dict(title=name, source=source, preview=source, author=author or '未列明，需复核',
                license=label, license_url=license_url, attribution=field('Attribution'),
                credit=field('Credit'), kind=FORMATS[mime][0], mime=mime, size=size,
                width=width, height=height, sha1=info['sha1'], path=url.path)


def query(**fields):
    params = dict(action='query', format='json', formatversion=2, prop='imageinfo',
                  iiprop='url|mime|size|extmetadata|sha1',
                  iiextmetadatafilter='Artist|Credit|LicenseShortName|LicenseUrl|Attribution|Restrictions',
                  **fields)
    data = request(API, '/w/api.php?'+urlencode(params), MAX_META)
    if not isinstance(data, dict):
        raise ValueError('Commons 接口返回格式错误。')
    if 'error' in data:
        if data['error'].get('code') == 'cirrussearch-too-busy-error':
            return []
        raise ValueError('Commons 无法完成检索。请检查检索词或稍后重试。')
    pages = data.get('query', {}).get('pages', [])
    rows = []
    for page in sorted(pages, key=lambda p: p.get('index', 0)):
        try:
            row = candidate(page)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            continue
        if row:
            rows.append(row)
    return rows


def search(words, kind):
    words = unicodedata.normalize('NFKC', words).strip()
    if (not re.fullmatch(r"[\w '(),-]{2,80}", words) or not any(c.isalpha() for c in words)
            or re.search(r'\d{5}|[A-Za-z0-9_-]{24}|\b(sk-|ghp_|github_pat_|bearer\b)', words, re.I)):
        raise ValueError('请仅提供 2 到 80 字的公开检索词，去掉密钥、路径、链接和账号。')
    filetype = 'bitmap' if kind == 'photo' else 'video'
    rows = query(generator='search', gsrnamespace=6, gsrlimit=24,
                 gsrsearch=words+' filetype:'+filetype)
    rows = [x for x in rows if x['kind'] == kind]
    if not rows:
        print('全文检索繁忙或没有符合筛选的条目，改用同站文件名前缀。')
        rows = query(generator='allpages', gapnamespace=6, gaplimit=40,
                     gapprefix=words[0].upper()+words[1:], gapfilterredir='nonredirects')
    return [x for x in rows if x['kind'] == kind][:12]


def selected(args):
    # Never trust a locally edited result list as a download URL or license.
    old = None
    if args.file is not None:
        if args.pick is not None:
            raise ValueError('--pick 只能配合 --list 使用。')
        name = check_name(args.file)
    else:
        if (not args.pick or args.pick < 1 or args.list.is_symlink()
                or not args.list.is_file() or args.list.stat().st_size > MAX_META):
            raise ValueError('请提供候选清单和从 1 开始的编号。')
        old = json.loads(args.list.read_bytes())[args.pick - 1]
        name = check_name(old['title'])
    rows = query(titles='File:'+name)
    if len(rows) != 1 or rows[0]['title'].replace('_', ' ') != name.replace('_', ' '):
        raise ValueError('未找到同名文件，或格式、许可、体积不满足初筛条件。')
    if old and any(old.get(k) != rows[0][k] for k in ('sha1', 'license', 'author', 'license_url', 'credit')):
        raise ValueError('文件或署名许可已变更，请重新查看候选。')
    return rows[0]


def process(path, record):
    kind, _, fmt = FORMATS[record['mime']]
    headers = {'mjpeg': b'\xff\xd8\xff', 'png_pipe': b'\x89PNG\r\n\x1a\n',
               'matroska': b'\x1aE\xdf\xa3', 'ogg': b'OggS'}
    with path.open('rb') as f:
        if not f.read(8).startswith(headers[fmt]):
            raise ValueError('文件头与声明的格式不符。')
    # No playlist, path, network access or auxiliary files for the decoders.
    common = ['-v', 'error', '-max_alloc', str(256 << 20), '-max_pixels', str(MAX_PIXELS),
              '-protocol_whitelist', 'fd', '-f', fmt, '-i', 'fd:']

    def run(cmd):
        with path.open('rb') as source:
            return subprocess.run(cmd, stdin=source, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, check=True, timeout=120).stdout

    info = json.loads(run(['ffprobe', *common, '-show_entries',
                           'stream=codec_type,codec_name,width,height', '-of', 'json']))
    videos = [x for x in info['streams'] if x['codec_type'] == 'video']
    codecs = {'mjpeg': {'mjpeg'}, 'png_pipe': {'png'},
              'matroska': {'vp8', 'vp9', 'av1'}, 'ogg': {'theora'}}
    if (len(videos) != 1 or videos[0]['width'] != record['width']
            or videos[0]['height'] != record['height'] or videos[0]['codec_name'] not in codecs[fmt]):
        raise ValueError('画面格式或尺寸与预期不符。')
    cmd = ['ffmpeg', '-nostdin', '-xerror', *common, '-map', '0:v:0', '-an', '-dn', '-sn']
    if kind == 'photo':
        run([*cmd, '-frames:v', '1', '-f', 'null', '-'])
        return path
    dst = path.with_suffix('.mp4')
    run([*cmd, '-map_metadata', '-1', '-map_chapters', '-1', '-t', '60',
         '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2', '-pix_fmt', 'yuv420p',
         '-c:v', 'libx264', '-crf', '18', '-maxrate', '10M', '-bufsize', '20M', str(dst)])
    if not 0 < dst.stat().st_size <= MAX_FILE:
        raise ValueError('转码后视频体积不合要求。')
    return dst


def digest(path):
    sha = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            sha.update(chunk)
    return sha.hexdigest()


def fetch(record, folder, tags):
    runtime_env.activate()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ('commons-' + record['sha1'][:16] + '.' + FORMATS[record['mime']][1])
    meta = target.with_name(target.name + '.json')
    if folder.is_symlink() or target.exists() or meta.exists():
        raise ValueError('请使用普通目录，且保留已有素材及伴随文件。')
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        src = Path(tmp) / 'source.bin'
        if request(HOST, record['path'], record['size'], src) != record['sha1']:
            raise ValueError('下载文件与 Commons 提供的校验值不一致。')
        path = process(src, record)
        changes = '视频转为静音 MP4，仅保留前 60 秒以内的画面' if record['kind'] == 'footage' else '原图'
        note = dict(record, tags=tags, reviewed=False, changes=changes, sha256=digest(path))
        note.pop('path')
        for key in ('size', 'sha1', 'mime', 'width', 'height'):
            note['source_' + key] = note.pop(key)
        side = Path(tmp) / 'note.json'
        side.write_text(json.dumps(note, ensure_ascii=False, indent=2), encoding='utf-8')
        # Publish complete files only, without clobbering a concurrent import.
        os.link(side, meta)
        try:
            os.link(path, target)
        except OSError:
            meta.unlink()
            raise
    print('已保存', target, '\n请检查内容、署名与许可。确认后把伴随 .json 的 reviewed 改为 true。')


def main(argv=None):
    parser = argparse.ArgumentParser(description='可选 Wikimedia Commons 检索。只提交公开检索词或文件名。')
    commands = parser.add_subparsers(dest='command')
    scan = commands.add_parser('search', help='查询照片或视频候选')
    scan.add_argument('words')
    scan.add_argument('--kind', choices=['photo', 'footage'], default='photo')
    scan.add_argument('-o', '--out', type=Path, required=True)
    get = commands.add_parser('fetch', help='核对一项候选后下载')
    choice = get.add_mutually_exclusive_group(required=True)
    choice.add_argument('--file')
    choice.add_argument('--list', type=Path)
    get.add_argument('--pick', type=int)
    get.add_argument('--tags', nargs='+', required=True)
    get.add_argument('-o', '--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'search':
            if args.out.exists():
                raise ValueError('请为新清单另选名称，保留旧清单。')
            rows = search(args.words, args.kind)
            if not rows:
                raise ValueError('没有符合初筛的候选。可换用英文关键词或直接指定公开文件名。')
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('x', encoding='utf-8') as f:
                json.dump(rows, f, ensure_ascii=False, indent=2)
            for i, row in enumerate(rows, 1):
                print(i, row['title'], row['license'], row['author'][:100], row['preview'])
        elif args.command == 'fetch':
            tags = list(dict.fromkeys(t.strip() for t in args.tags))
            if len(tags) > 32 or any(not 1 <= len(t) <= 48 or not t.isprintable() for t in tags):
                raise ValueError('请提供至多 32 个简短单行标签，单个不超过 48 个字。')
            fetch(selected(args), args.out, tags)
        else:
            parser.print_help()
        return 0
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, RecursionError,
            http.client.HTTPException, subprocess.SubprocessError) as exc:
        detail = str(exc) if isinstance(exc, (ValueError, OSError)) else '检查候选编号、联网、安装和媒体格式。'
        print('未完成。', detail, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
