"""Portable editorial checks. No calls to the network, file paths or model execution."""
from __future__ import annotations

from datetime import date
import ipaddress
import re
from urllib.parse import parse_qsl, urlsplit

import diagram
import mathcheck

MODES = {"research": "资料解说", "math": "计算推导", "story": "虚构故事"}
ROLES = {"question": "问题", "example": "举例", "fact": "事实", "view": "观点", "math": "推算"}
FIELDS = {"topic": "原始选题", "question": "实际回答", "audience": "观众",
          "premise": "前提核查", "angle": "本期观点", "counterpoint": "另一种解释",
          "discarded": "删改与边界", "voice": "口吻"}
TREND = re.compile(r"越来越|逐年|日益|持续(?:走高|增长|下降|上升)|一年比一年")
STATS = re.compile(r"调查(?:中|发现|显示|说|里|表明)|研究(?:发现|证实|显示|表明)|数据显示|据统计|受访者|实验发现|统计显示")
PERCENT = re.compile(r"(?<![\d.])(\d{1,4}(?:\.\d+)?)\s*(?:[%％]|(?i:per\s*cent)\b)|百分之([零一二两三四五六七八九十百点〇\d.]+)")
DIGITS = dict(zip("零一二三四五六七八九〇两", "012345678902"))


def need(obj, key, context="", limit=600):
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip() or len(val) > limit or any(c in val for c in '\r\n\x00'):
        raise ValueError(f"{context} {key} 需要 1 至 {limit} 字的单行文字")
    return val.strip()


def strings(items, key, low=1, high=12):
    if not isinstance(items, list) or not low <= len(items) <= high:
        raise ValueError(f'{key} 应含 {low} 到 {high} 项')
    if not all(isinstance(s, str) and s.strip() and len(s) <= 200 and '\n' not in s and '\r' not in s for s in items):
        raise ValueError(f'{key} 应为非空短句数组')
    if len(set(s.strip().casefold() for s in items)) != len(items):
        raise ValueError(f'{key} 存在重复条目')
    return items


def host(url):
    parts = urlsplit(url)
    domain = (parts.hostname or '').lower().rstrip('.').removeprefix('www.')
    if (parts.scheme != 'https' or parts.username is not None or parts.port not in (443, None)
            or '.' not in domain or not re.fullmatch(r'[a-z0-9.-]+', domain)
            or domain.endswith(('.invalid', '.example', '.local', '.test', '.localhost', '.internal'))
            or domain in ('example.com', 'example.net', 'example.org')
            or any(c.isspace() or c in '<>\\' for c in url)):
        raise ValueError("证据需要指向公开原文的 HTTPS 链接")
    try:
        ipaddress.ip_address(domain)
    except ValueError:
        return domain
    raise ValueError("请用出版机构的公开域名")


def source_key(url):
    parts = urlsplit(url)
    pairs = sorted((k, v) for k, v in parse_qsl(parts.query, max_num_fields=40)
                   if not k.lower().startswith(('utm_', 'fbclid', 'gclid', 'mc_')))
    return (host(url), parts.path.rstrip('/'), tuple(pairs))


def check_source(src):
    if not isinstance(src, dict):
        raise ValueError('evidence 中每项应为对象')
    key = need(src, 'id', 'evidence', 20)
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_-]*', key):
        raise ValueError('来源 id 请用 A、B 等简短编号')
    for field in ('publisher', 'title', 'published', 'locator', 'scope', 'limit'):
        need(src, field, key)
    domain = host(need(src, 'url', key, 1500))
    quote = need(src, 'quote', key, 220)
    if sum(c.isalnum() for c in quote) < 6 or len(quote.split()) > 25:
        raise ValueError(f"{key} 需要有辨识度的短原文，不超过 25 词")
    if src.get('method') not in ('read', 'match', 'snapshot'):
        raise ValueError(f'{key} method 填 read（打开原文核读）、match（网页匹配）或 snapshot（本地副本）')
    seen = date.fromisoformat(need(src, 'accessed', key, 10))
    if seen > date.today():
        raise ValueError(f'{key} 核读日期不能在未来')
    if src['method'] in ('match', 'snapshot'):
        r = src.get('receipt')
        if (not isinstance(r, dict) or any(src[k] != r.get(k) for k in ('url', 'quote', 'accessed'))
                or not re.fullmatch('[0-9a-f]{64}', str(r.get('sha256', '')))):
            raise ValueError(f'{key} 记录与链接、原文或日期不一致，请重新核对')
        if r.get('snapshot', False) is not (src['method'] == 'snapshot'):
            raise ValueError(f'{key} 不能混用本地副本与网页记录')
        host(need(r, 'final_url', key, 1500))
    elif 'receipt' in src:
        raise ValueError(f'{key} read 模式不接受匹配记录')
    return domain


def chinese_num(raw):
    """Parse ordinary percentages such as 七十九 or 三点五, without fuzzy rounding."""
    def digit(ch):
        return DIGITS.get(ch, ch)
    left, _, fraction = raw.replace('.', '点').partition('点')
    if '百' in left:
        if left != '一百':
            raise ValueError('该百分比写法无法自动核对，请改用数字')
        left = '100'
    if '十' in left:
        a, _, b = left.partition('十')
        left = digit(a or '一') + digit(b or '零')
    number = ''.join(map(digit, left)) + '.' + ''.join(map(digit, fraction))
    return float(number)


def percentages(text):
    return {chinese_num(a or b) for a, b in PERCENT.findall(text)}


def labels(node):
    if isinstance(node, list):
        for sub in node:
            yield from labels(sub)
    if isinstance(node, dict):
        for field in ('text', 'heading', 'sub', 'label', 'title', 'tagline', 'source'):
            if isinstance(node.get(field), str):
                yield node[field]
        for field in ('items', 'pair', 'lines', 'messages', 'cover_lines', 'captions'):
            if isinstance(node.get(field), list):
                yield from node[field]
        for field in ('children', 'draw', 'cover_draw'):
            yield from labels(node.get(field))


def check(data, required=False):
    """Return auditable results. The assistant, not this check, interprets source material."""
    sums = mathcheck.check(data)
    if 'editorial' not in data:
        if required or any(isinstance(s, dict) and ('basis' in s or 'role' in s) for s in data.get('scenes', [])):
            raise ValueError("缺少 v0.3 编导记录 editorial，请按 DIRECTING.md 补充")
        return {'mode': 'legacy', 'math': sums, 'facts': [], 'matched': [], 'snapshots': [], 'read': []}
    ed = data['editorial']
    if not isinstance(ed, dict) or ed.get('mode') not in MODES:
        raise ValueError('editorial.mode 应为 research、math 或 story')
    mode = ed['mode']
    for name in FIELDS:
        need(ed, name, 'editorial', 1200)
    if mode != 'math' and data.get('sources'):
        raise ValueError('v0.3 编导使用 editorial.evidence 或 math_checks，删除重复的根字段 sources')
    items = ed.get('evidence', [])
    if not isinstance(items, list) or len(items) > 20:
        raise ValueError("evidence 应为不超过 20 项的数组")
    if mode == 'research':
        strings(ed.get('queries'), '检索与反查 queries', 2)
        if len(items) < 2:
            raise ValueError('资料解说需至少两份独立原文，请补充证据或暂停')
    elif items:
        raise ValueError('涉及真实外部资料请选 research')
    if mode == 'math' and not sums:
        raise ValueError('计算推导需要 math_checks 绑定结论')
    sources, urls, quotes, publishers = {}, set(), set(), set()
    for src in items:
        check_source(src)
        keys = {source_key(src['url']), source_key(src.get('receipt',{}).get('final_url',src['url']))}
        quote = ''.join(src['quote'].split()).casefold()
        if src['id'] in sources or keys.intersection(urls) or quote in quotes:
            raise ValueError('证据编号、链接或摘录重复，转载和同一原文只算一次')
        sources[src['id']] = src
        urls.update(keys)
        quotes.add(quote)
        publishers.add(''.join(src['publisher'].split()).casefold())
    if mode == 'research' and len(publishers) < 2:
        raise ValueError('请核查另一家独立机构的原始材料')
    expanded = diagram.expand(data)
    headline = ' '.join(labels(expanded))
    trend = False
    if mode == 'research':
        trend = bool(TREND.search(headline))
        if percentages(headline) - percentages(' '.join(s['quote'] for s in items)):
            raise ValueError('标题或封面百分比缺少对应原文')
    facts, used = [], set()
    for i, scene in enumerate(expanded['scenes'], 1):
        where = f"第 {i} 镜"
        role = scene.get('role')
        if role not in ROLES:
            raise ValueError(f"{where} 需要 role（question、example、fact、view 或 math）")
        if role == 'math' and not sums:
            raise ValueError(f'{where} 推算需要 math_checks')
        words = ' '.join(labels(scene))
        if mode == 'research':
            trend |= bool(TREND.search(words))
        numbers = percentages(words)
        if scene.get('kind') == 'bars' and scene.get('unit') in ('%', '％'):
            numbers.update(scene['values'])
        if role != 'fact':
            if 'basis' in scene or STATS.search(words) or (numbers and role != 'math'):
                raise ValueError(f'{where} 含统计说法或出处，请用 fact 并说明证据')
            continue
        basis = scene.get('basis')
        if not isinstance(basis, dict) or basis.get('line') != scene['text']:
            raise ValueError(f"{where} 事实口播和 basis.line 不一致，修改后请重新核读")
        need(basis, 'why', where)
        refs = strings(basis.get('refs'), where+' refs')
        if set(refs) - sources.keys():
            raise ValueError(f"{where} 引用了不存在的来源")
        if numbers - percentages(' '.join(sources[k]['quote'] for k in refs)):
            raise ValueError(f"{where} 百分比和对应摘录不符，检查文字、图示和样本")
        used.update(refs)
        facts.append(i)
    if set(sources) != used:
        raise ValueError('每份原文都要在事实镜头中使用，未用 ' + ', '.join(sorted(sources.keys()-used)))
    if trend:
        comp = ed.get('comparison')
        if not isinstance(comp, dict):
            raise ValueError('趋势词需要同口径的前后数据 comparison，证据不足请收窄题目、画面和旁白')
        need(comp, 'metric')
        refs = strings(comp.get('refs'), 'comparison.refs')
        if set(refs) - used:
            raise ValueError('趋势依据需在片中说明')
        years = []
        quotes = ' '.join(sources[k]['quote'] for k in refs)
        for key in ('before','after'):
            entry = need(comp, key)
            year = re.search(r'(?<!\d)((?:1|2)\d{3})(?!\d)', entry)
            if not year or not re.search(r'\d', entry[year.end():]):
                raise ValueError('前后两项都要有四位年份和其后的阿拉伯数字指标值')
            if percentages(entry) - percentages(quotes):
                raise ValueError('跨期百分比与摘录不符')
            years.append(int(year[1]))
        if years[0] >= years[1]:
            raise ValueError('跨年趋势需要按时间先后列出两个不同年份')
    if mode == 'research' and not any(s.get('role') == 'view' for s in data['scenes']):
        raise ValueError('请将创作者的解释或建议单列为 view，与事实分开')
    return dict(mode=mode, math=sums, facts=facts,
                matched=[k for k,s in sources.items() if s['method']=='match'],
                snapshots=[k for k,s in sources.items() if s['method']=='snapshot'],
                read=[k for k,s in sources.items() if s['method']=='read'])


def summary(result):
    if result['mode'] == 'legacy':
        msg = "兼容模式，未提交 v0.3 编导记录。"
    else:
        msg = (f"编导记录通过结构检查。{len(result['facts'])} 个事实镜头，"
               f"{len(result['matched'])} 份原页匹配记录，{len(result['snapshots'])} 份副本匹配记录，{len(result['read'])} 份助手核读记录。")
    return msg + f"复算 {len(result['math'])} 项。未自动判定事实真伪。"


def report(data, result):
    """Plain text for opening on a fresh system, plus a compact source list."""
    cards = data.get('editorial')
    if cards is None:
        return summary(result), data.get('sources') or result['math'] or ['没有提供来源。事实性内容待核实。']
    source_notes = []
    lines = [data['title'], MODES[cards['mode']] + '  ·  友聊剪辑', '', summary(result), '']
    for key, label in FIELDS.items():
        lines += [label, cards[key], '']
    if cards['mode'] == 'research':
        lines += ['检索和反查'] + ['  • '+q for q in cards['queries']] + ['']
        comp = cards.get('comparison')
        if isinstance(comp, dict):
            lines += ['跨期比较', str(comp.get('metric','')), str(comp.get('before','')), str(comp.get('after','')), '']
    lines += ['逐镜口播和查证']
    for i, scene in enumerate(data['scenes'], 1):
        lines += ['', f"{i:02d}  {ROLES[scene['role']]}    {scene['text']}"]
        if scene['role'] == 'fact':
            b = scene['basis']
            lines += ['  ['+' / '.join(b['refs'])+']  '+b['why']]
    for s in cards.get('evidence', []):
        shots = [str(i) for i, sc in enumerate(data['scenes'],1) if s['id'] in sc.get('basis',{}).get('refs',[])]
        method = {'match':'附网页短引文匹配记录','snapshot':'仅匹配已保存副本，未核实副本来源',
                  'read':'助手阅读原文，未附自动匹配记录'}[s['method']]
        source_notes.append('\n'.join([f"[{s['id']}]  {s['publisher']} · {s['published']}  第 {'、'.join(shots)} 镜",
                          s['title'], s['url'], s['locator'], '原文摘录　'+s['quote'],
                          '适用范围　'+s['scope'], '不能推出　'+s['limit'],
                          s['accessed']+'　'+method]))
    if cards['mode'] == 'math':
        source_notes.extend(data.get('sources', []))
    source_notes += result['math']
    if not source_notes:
        source_notes = ['虚构故事。情节为创作，不作事实引用。']
    lines += ['', '原始材料和复算', '', '\n\n'.join(source_notes), '',
              '说明　摘录匹配只核对短句是否出现在网页中。来源独立性、译文和解释仍需复核。']
    return '\n'.join(lines), source_notes
