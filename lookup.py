"""Optional Crossref lead search. Only explicit CLI calls send public keywords.

API reference https://api.crossref.org/swagger-ui/index.html
No account, browser state, original manuscript or project is required.
"""
from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import re
import sys
import time
import unicodedata
from urllib.parse import quote, urlencode

NOTICE = '仅供查找文献线索。未阅读原文，不能作为核查凭据。请打开原文核对研究对象、结论和局限。'
HOST = 'api.crossref.org'
MAX_BYTES = 128 * 1024


def queries(path):
    """Check the entire input before any request. A caller must still redact it."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError('请单独准备不超过 4 KB 的公开检索词文件。')
    values = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(values, list) or not 1 <= len(values) <= 4:
        raise ValueError('检索词须为包含 1 到 4 个短语的 JSON 数组。')
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError('每个公开检索词都应是短文本。')
        term = unicodedata.normalize('NFKC', value).strip()
        if (not 2 <= len(term) <= 96 or not re.fullmatch(r"[\w '(),-]+", term)
                or re.search(r"\d{5}|[A-Za-z0-9_-]{24}|(?:\d[ -]*){8}|\b(?:sk-|ghp_|github_pat_|bearer\b)", term, re.I)
                or not any(ch.isalpha() for ch in term)):
            raise ValueError('请只提供 2 到 96 字的公开关键词，移除账号、联系方式、链接、路径和特殊符号。')
        if term not in result:
            result.append(term)
    return result


def published(item):
    for key in ('published', 'published-online', 'published-print', 'issued'):
        field = item.get(key)
        parts = field.get('date-parts') if isinstance(field, dict) else None
        if (isinstance(parts, list) and parts and isinstance(parts[0], list)
                and 1 <= len(parts[0]) <= 3 and all(type(n) is int for n in parts[0])):
            return '-'.join(f'{n:02d}' for n in parts[0])
    return None


def parse(body):
    response = json.loads(body)
    if not isinstance(response, dict) or response.get('status') != 'ok':
        raise ValueError('Crossref 没有返回有效结果。')
    message = response.get('message')
    if not isinstance(message, dict) or not isinstance(message.get('items'), list):
        raise ValueError('Crossref 返回的文献列表格式有误。')
    leads = []
    for item in message['items'][:5]:
        if not isinstance(item, dict):
            continue
        doi, titles, publisher = item.get('DOI'), item.get('title'), item.get('publisher')
        if not isinstance(doi, str) or not re.fullmatch(r'10\.\d{4,9}/\S{1,500}', doi):
            continue
        if not isinstance(titles, list) or not titles or not isinstance(titles[0], str):
            continue
        title = ' '.join(titles[0].split())
        if title:
            # Only construct DOI landing links. Never open third-party URLs from metadata.
            leads.append(dict(title=title[:600], doi=doi, date=published(item),
                              publisher=publisher[:250] if isinstance(publisher, str) else None,
                              url='https://doi.org/' + quote(doi, safe='/')))
    return leads


def search(term):
    params = urlencode({'query.bibliographic': term, 'rows': 5,
                        'select': 'title,DOI,publisher,published,published-online,published-print,issued'})
    # A single direct HTTPS connection. No redirects, proxies, cookies or .netrc.
    conn = http.client.HTTPSConnection(HOST, timeout=15)
    try:
        conn.request('GET', '/works?' + params,
                     headers={'Accept': 'application/json', 'User-Agent': 'YouliaoCut/0.5'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f'Crossref 返回 HTTP {response.status}。未跟随跳转，请稍后重试或改用公开检索。')
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError('Crossref 响应过大，已停止。')
        return parse(body)
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description='将脱敏后的公开关键词发送给 Crossref。' + NOTICE)
    parser.add_argument('--input', required=True, type=Path, help='只含公开短语的 JSON 数组')
    parser.add_argument('--out', required=True, type=Path, help='新建的线索文件')
    args = parser.parse_args(argv)
    try:
        terms = queries(args.input)
        if args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir():
            raise ValueError('请选择现有目录中的新文件名，已有文件不会覆盖。')
        print(f'将向 Crossref 发送 {len(terms)} 组公开检索词。' + NOTICE, flush=True)
        results = []
        for term in terms:
            if results:
                time.sleep(1)
            results.append({'query': term, 'items': search(term)})
        data = {'notice': NOTICE, 'provider': 'Crossref', 'results': results}
        payload = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        with args.out.open('xb') as stream:
            stream.write(payload.encode('utf-8'))
        count = sum(len(row['items']) for row in results)
        print(f'找到 {count} 条待核对线索。')
        return 0
    except (ValueError, OSError, RecursionError, http.client.HTTPException) as exc:
        print('未完成检索。' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
