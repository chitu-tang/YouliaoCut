"""Optional, explicit check of a short quote in one public HTTPS page.

A match records the page bytes' digest and a short excerpt. It cannot establish
the truth, context, independence or suitability of the source. No project file
is read automatically and rendering never calls this downloader.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import time
import unicodedata
from urllib.parse import quote as escape_url, urljoin, urlsplit

MAX_SIZE = 4 * 1024 * 1024
TIMEOUT = 10
REDIRECTS = 3


def _target(url):
    if (not isinstance(url, str) or not 1 <= len(url) <= 2048 or '\\' in url
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)):
        raise ValueError("网址含有空格、非法字符或过长")
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or any(c in parts.netloc for c in ':@'):
        raise ValueError("仅接受公开 HTTPS 域名，不能带账号、密码或端口")
    host = parts.hostname.encode('idna').decode('ascii').lower()
    if (not re.fullmatch(r'(?:[a-z0-9-]{1,63}\.)+[a-z][a-z0-9-]{1,62}', host)
            or host.endswith(('.local', '.localhost', '.internal', '.lan', '.home.arpa'))):
        raise ValueError("请使用公开网站域名")
    path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
    return host, escape_url(path, safe="/%?&=+:;@,~!$'()*-._")


def _connect(host):
    # Resolve once, validate *all* candidates, then dial their numeric addresses.
    # Connecting directly also avoids proxies from the user's environment.
    targets = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in targets:
        ip = ipaddress.ip_address(addr[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
            raise ValueError("网址解析到了非公开地址，已停止访问")
    ctx = ssl.create_default_context()
    error = OSError("没有可连接的地址")
    for family, kind, proto, _, addr in targets[:3]:
        with socket.socket(family, kind, proto) as sock:
            sock.settimeout(TIMEOUT)
            try:
                sock.connect(addr)
            except OSError as exc:
                error = exc
                continue
            conn = http.client.HTTPSConnection(host, context=ctx, timeout=TIMEOUT)
            conn.auto_open = False
            conn.sock = ctx.wrap_socket(sock, server_hostname=host)
            return conn
    raise error


def _fetch(url):
    deadline = time.monotonic() + 35
    for _ in range(REDIRECTS + 1):
        host, path = _target(url)
        with closing(_connect(host)) as conn:
            conn.request('GET', path, headers={'User-Agent': 'YouliaoCut/0.4 sourcecheck',
                                               'Accept': 'text/html, text/plain',
                                               'Accept-Encoding': 'identity'})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader('Location')
                    if not location:
                        raise ValueError("重定向没有目标")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise ValueError(f"网页请求返回 HTTP {response.status}")
                mime = response.headers.get_content_type()
                if mime not in ('text/html', 'text/plain', 'application/xhtml+xml'):
                    raise ValueError("只支持 HTML 或纯文本，其他格式请在浏览器核对")
                if response.getheader('Content-Encoding', 'identity').lower() != 'identity':
                    raise ValueError("网页需要额外解压，请在浏览器核对")
                raw = bytearray()
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError("网页读取超时")
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    raw.extend(chunk)
                    if len(raw) > MAX_SIZE:
                        raise ValueError("网页超过 4 MiB，请在浏览器核对")
                if response.length:
                    raise ValueError("网页下载不完整")
                return url, mime, response.headers.get_content_charset(), bytes(raw)
    raise ValueError("网页重定向次数过多")


class _Page(HTMLParser):
    skip = {'script', 'style', 'noscript', 'template', 'svg', 'nav', 'footer'}
    blocks = {'p', 'li', 'div', 'br', 'td', 'th', 'h1', 'h2', 'h3', 'article', 'section'}

    def __init__(self):
        super().__init__()
        self.excluded = []
        self.in_title = False
        self.title = []
        self.body = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.excluded.append(tag)
        elif tag == 'title':
            self.in_title = True
        elif tag in self.blocks:
            self.body.append(' ')

    def handle_endtag(self, tag):
        if self.excluded and tag == self.excluded[-1]:
            self.excluded.pop()
        elif tag == 'title':
            self.in_title = False
        elif tag in self.blocks:
            self.body.append(' ')

    def handle_data(self, data):
        if not self.excluded:
            (self.title if self.in_title else self.body).append(data)


def _normalize(value):
    # Preserve numbers, decimal separators, negation, word boundaries and case.
    value = unicodedata.normalize('NFKC', value)
    value = value.translate(str.maketrans("“”‘’‐‑–—", "\"\"''----", "\u200b\u00ad"))
    return ' '.join(value.split())


def _decode(raw, encoding):
    if not encoding:
        meta = re.search(rb'charset\s*=\s*["\']?([\w-]+)', raw[:2048], re.I)
        encoding = meta[1].decode('ascii') if meta else 'utf-8'
    encoding = encoding.lower().replace('_', '-')
    encoding = {'utf-8': 'utf-8-sig', 'utf8': 'utf-8-sig',
                'gb2312': 'gb18030', 'gbk': 'gb18030'}.get(encoding, encoding)
    if encoding not in ('utf-8-sig', 'ascii', 'us-ascii', 'gb18030', 'big5',
                        'iso-8859-1', 'windows-1252'):
        raise ValueError("网页编码不受支持，请在浏览器核对")
    return raw.decode(encoding)


def _snapshot(url, path):
    """Check a user-supplied copy locally. The URL is an unverified label."""
    _target(url)  # syntax only, never resolve or fetch a snapshot's label
    path = Path(path)
    suffix = path.suffix.lower()
    if (str(path).replace('\\', '/').startswith('//') or suffix not in ('.txt', '.html', '.htm')
            or path.is_symlink() or not path.is_file()):
        raise ValueError("副本应为本地普通 UTF-8 HTML 或 TXT 文件，不能是符号链接")
    def opener(name, flags):
        return os.open(name, flags | getattr(os, 'O_NOFOLLOW', 0))
    with open(path, 'rb', opener=opener) as handle:
        raw = handle.read(MAX_SIZE + 1)
    if len(raw) > MAX_SIZE or b'\x00' in raw:
        raise ValueError("副本必须是 4 MiB 以内的 UTF-8 文本")
    return url, 'text/plain' if suffix == '.txt' else 'text/html', 'utf-8', raw


def receipt(url, quote, snapshot=None):
    if not isinstance(quote, str):
        raise ValueError("请提供一段短原文")
    quote = ' '.join(quote.split())
    if sum(c.isalnum() for c in quote) < 6 or len(quote) > 220 or len(quote.split()) > 25:
        raise ValueError("短原文至少含 6 个文字或数字，至多 25 个空格分词、220 个字符")
    final, mime, charset, raw = _fetch(url) if snapshot is None else _snapshot(url, snapshot)
    body = _decode(raw, charset)
    title = ''
    if mime != 'text/plain':
        page = _Page()
        page.feed(body)
        page.close()
        title = ' '.join(''.join(page.title).split())[:150]
        body = ''.join(page.body)
    if _normalize(quote) not in _normalize(body):
        raise ValueError("未在网页正文匹配短原文。请核对原文、页面版本或浏览器动态内容")
    record = dict(url=url, final_url=final, quote=quote, title=title,
                  accessed=datetime.now(timezone.utc).date().isoformat(), sha256=sha256(raw).hexdigest())
    if snapshot is not None:
        record['snapshot'] = True
    return record


def _read(path):
    with path.open('rb') as handle:
        raw = handle.read(16385)
    if len(raw) > 16384:
        raise ValueError("输入文件过大")
    return raw.decode('utf-8-sig')


def main(argv=None):
    parser = argparse.ArgumentParser(description='核对单个公开网页是否包含短原文。默认联网，--snapshot 只读本地副本。')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--input', type=Path, help='包含 url、quote 的 UTF-8 JSON 文件')
    group.add_argument('--url', help='公开 HTTPS 网页')
    quotes = parser.add_mutually_exclusive_group()
    quotes.add_argument('--quote', help='短原文')
    quotes.add_argument('--quote-file', type=Path, help='只包含短原文的 UTF-8 文件')
    parser.add_argument('--snapshot', type=Path, help='已保存的 UTF-8 HTML 或 TXT 副本。离线匹配无法验证来源。')
    parser.add_argument('--out', type=Path, required=True, help='新建凭据 JSON 文件')
    args = parser.parse_args(argv)
    try:
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("凭据文件已存在，请使用新文件名")
        if args.input:
            if args.quote is not None or args.quote_file:
                parser.error('--input 不能和引文选项同时使用')
            doc = json.loads(_read(args.input))
            if not isinstance(doc, dict) or set(doc) != {'url', 'quote'}:
                raise ValueError("输入文件应只含 url 和 quote")
            url, quote = doc['url'], doc['quote']
        else:
            url = args.url
            quote = _read(args.quote_file) if args.quote_file else args.quote
        record = receipt(url, quote, args.snapshot)
        with args.out.open('x', encoding='utf-8') as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
            f.write('\n')
    except (ValueError, OSError, http.client.HTTPException, RecursionError) as exc:
        parser.exit(1, f"未核对成功。{exc}\n")
    if args.snapshot:
        print("仅匹配本地保存的副本，未联网，无法验证来源。核对日期与摘要均针对副本。")
    else:
        print("网页包含短原文。还需核对语境、样本与结论。")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
