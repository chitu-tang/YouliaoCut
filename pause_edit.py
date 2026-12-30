"""Word-clock-guided edits to a single take. No files, resynthesis or gain changes."""
from __future__ import annotations

from copy import deepcopy
import re

import numpy as np

from director import _plain
from review_sound import _levels
from story_clock import _check_clock, _script, _tokens
from voice_model import RATE

_MS = RATE // 1000
_PUNCT = re.compile(r'[，,、。.!！?？…；;：:—]+')
_STOP = r'(?:停|等|顿|留白|留一拍|留出|留个|歇|缓一缓)'


def _marked(left, note):
    """Explicit requests such as 说完「这句话」停半拍 override all pace heuristics."""
    for phrase in re.findall(r'[「“‘"『]([^」”’"』]+)[」”’"』](?:之?后|[，, ]|稍|再|要|请){0,5}'+_STOP, note):
        if _plain(phrase) and left.endswith(_plain(phrase)):
            return True
    return bool(re.search(r'(?:你听|听听|你看|看这里|请看|注意看|仔细看|瞧|猜猜看|先别急|等一下)$', left))


def _intent(left, right, mark, cross, cue, scene, following, item, style, instruction):
    """Return a listening intention and a soft ceiling, in ms. None protects the gap."""
    acting = item.get('direction', {})
    delivery = scene.get('delivery', {})
    beat = scene.get('beat', {})
    kind = beat.get('kind', acting.get('beat'))
    note = acting.get('instruction', delivery.get('acting', {}).get('instruction', ''))
    if _marked(left, instruction+'。'+note) or '…' in mark or '—' in mark:
        return '指定留白', None, '提示听众注意或有明确停顿指令'
    if not cross:
        if any(x['cue'] == cue and x.get('pause_ms', 0)>0 for x in delivery.get('cues', [])):
            return '表演停顿', None, '分镜指定了此处的停顿'
        if beat.get('cue') == cue+1 and beat.get('sound', 'off') != 'off':
            return '拟音留白', None, '为下一拍的拟音留出空间'
    if re.search('[?？]', mark):
        if re.search('等一拍|想一想|留悬念|等回答', note):
            return '提问等待', None, '留时间让听众想答案'
        return '提问', 1100, '给听众留一点反应时间'
    if cross and following.get('beat', {}).get('kind') == 'close':
        return '进入收尾', 900, '在结尾接话前保留换气'
    if cross and (kind in ('show','answer','turn') or re.search('等|看清|停留|放慢|留在|静下',
                    right[:2]+beat.get('focus','')+delivery.get('reason',''))):
        return '画面停留', 1160, '保留上一镜动作与观察时间'
    if kind == 'close' or re.search('惊喜|试探|迟疑|期待|歉意|疑惑', acting.get('emotion', '')):
        return '情绪转折', 990, '保留情绪变化的空间'
    if not mark and not cross:
        return '句中长停', 850, '句中出现较长间隔'
    if not cross and re.search('[，,、;；：:]', mark):
        return '句内衔接', 600, '同一句话按意思连起来'
    if re.search('悬念|猜一猜|等一等|留一拍', note+beat.get('focus','')):
        return '悬念', 1080, '保留悬念'
    return '自然换气', {'story':840,'explain':760}.get(style,700)+(60 if cross else 0), '保留自然换气'


def _boundaries(items, scenes, starts, script, tokens, style, instruction):
    marks, owners = {}, []
    for si, (item, scene, cues) in enumerate(zip(items, scenes, starts)):
        text = scene['text']
        base = cues[0]
        owners.extend([si]*len(_plain(text)))
        for match in _PUNCT.finditer(text):
            k = base+len(_plain(text[:match.start()]))
            # Do not turn a decimal point into a sentence break.
            if k < len(script) and script[k] != '.':
                marks[k] = match.group()
    for k in range(1,len(script)):
        i, j = owners[k-1], owners[k]
        lhs, rhs = tokens[k-1:k+1]
        a, b = (lhs.end, rhs.start) if lhs and rhs and lhs is not rhs else (None, None)
        ms = round((b-a)*1000) if a is not None else None
        if i == j and k not in marks and (ms is None or ms<850):
            continue
        left = script[max([k-16,starts[i][0]]+[x for x in marks if x<k]):k]
        right = script[k:min([k+16]+[x for x in marks if x>k])]
        cue = starts[i].index(k) if k in starts[i] else -1
        kind, target, reason = _intent(left,right,marks.get(k,''),i!=j,cue,scenes[i],scenes[j],
                                         items[i],style,instruction)
        yield dict(left=left,right=right,shot=i+1,next_shot=j+1,kind=kind,action='keep',
                   reason=reason,before_ms=ms,after_ms=ms,target_ms=target,start=a,end=b,
                   edited_start=a,edited_end=b,breath=False,cut=None)


def _quiet(pcm, a, b, floor):
    """Look only between words. Preserve at least 120 ms on *each* inner edge.

    Soft synthesis noise may have a slow DC drift. Use within-frame AC for
    quietness, with separate absolute peak and impulse guards. Guard sustained
    soft air as well as short syllable tails. This cannot identify breaths for
    certain, so never remove detected activity or bridge across it.
    """
    start = round(a*RATE)+120*_MS
    n = (round(b*RATE)-120*_MS-start)//(10*_MS)
    if n < 6:
        return [], False
    raw = pcm[start:start+n*10*_MS].reshape(n,-1).astype(float)
    ac = raw-raw.mean(axis=1,keepdims=True)
    rms = np.sqrt(np.mean(ac*ac,axis=1))
    sustained = np.convolve(rms, np.ones(6)/6, mode='same')
    safe = ((rms < floor*2) & (sustained < floor) &
            (np.max(abs(raw),axis=1)<305) & (np.max(abs(ac),axis=1)<floor*5))
    breath = bool(np.any((sustained>=floor) & (sustained<150)))
    edges = np.flatnonzero(np.diff(np.r_[False,safe,False])).reshape(-1,2)
    # Further margin on both sides of potential breath or voice.
    spans = [(start+(int(i)+5)*10*_MS, start+(int(j)-5)*10*_MS)
             for i,j in edges if j-i>=18]
    return spans, breath


def _splice(pcm, spans, want):
    """Prefer two near-zero, matched samples. Never change a retained sample."""
    for lo,hi in sorted(spans,key=lambda p:p[0]-p[1]):
        # Allow small reductions of the intended cut to find a quiet seam.
        maximum = min(hi-lo, want)
        for frac in (1., .85, .65, .5):
            length = int(maximum*frac)
            if length<80*_MS:
                break
            a = np.arange(lo,hi-length+1, _MS//2)
            b = a+length
            x,y = pcm[a-1].astype(int),pcm[b].astype(int)
            cost = 24*abs(x-y)+abs(x)+abs(y)+abs((a+b)-(lo+hi))/(hi-lo)
            valid = (abs(x-y)<=5) & (abs(x)+abs(y)<=240)
            if np.any(valid):
                k = np.argmin(np.where(valid,cost,np.inf))
                return [int(a[k]),int(b[k])]
    return None


def _whole_clock(events, script, duration):
    """Unlike partial picture alignment, editing requires a complete clock."""
    if not isinstance(events,list) or not events:
        return False
    chunks = []
    for event in events:
        if not isinstance(event,dict) or not isinstance(event.get('words'),list):
            return False
        for w in event['words']:
            if not isinstance(w,dict) or not isinstance(w.get('word'),str):
                return False
            a,b = w.get('startTime'),w.get('endTime')
            if (not all(type(t) in (int,float) for t in (a,b))
                    or not 0<=a<=b<=duration+.08):
                return False
            chunks.append(_plain(w['word']))
    return ''.join(chunks)==script


def _remap(events, rows, cuts):
    def shift(t):
        return t-sum(max(0,min(t-a/RATE,(b-a)/RATE)) for a,b in cuts)
    result = deepcopy(events)
    for event in result:
        for word in event['words']:
            for key in ('startTime','endTime'):
                if key in word:
                    word[key] = shift(word[key])
    for row in rows:
        if row['start'] is not None:
            row['edited_start'] = shift(row['start'])
            row['edited_end'] = shift(row['end'])
            row['after_ms'] = round(1000*(row['edited_end']-row['edited_start']))
    return result


def optimize(pcm, events, items, scenes, style, instruction=''):
    """Return PCM, absolute word times and an auditable cut list in original samples."""
    script, starts = _script(items)
    if len(scenes)!=len(items) or ''.join(_plain(s['text']) for s in scenes)!=script:
        raise ValueError('分镜与连读文稿不一致')
    level = _levels(pcm,RATE)
    duration = len(pcm)/RATE
    tokens = []
    if level and level['active']>=3 and _whole_clock(events,script,duration):
        tokens = _check_clock(_tokens(events,script,duration),level)
    if not tokens or not all(tokens):
        tokens = [None]*len(script)
    rows = list(_boundaries(items,scenes,starts,script,tokens,style,instruction))
    report = dict(pauses=rows,cuts=[],warnings=[])
    if not all(tokens):
        note = '整篇字时缺失或与文字、发声不符，保留完整原音'
        report['warnings'].append(note)
        for row in rows:
            row.update(action='review',reason=note)
        return pcm,events,report

    floor = min(23.,max(5.,float(np.percentile(level['env'],85))*.015))
    budget = len(pcm)*8//100
    pending = []
    for row in rows:
        ms,target = row['before_ms'],row['target_ms']
        if ms is None:
            row.update(action='review', reason='位于同一个词内，没有独立字时')
            continue
        spans,row['breath'] = _quiet(pcm,row['start'],row['end'],floor)
        if target is None:
            continue
        if ms>3200:
            row.update(action='review',reason='间隔异常长，请核听字时和画面')
        elif ms-target<130:
            row['reason'] += '，时长合适'
        else:
            pending.append((ms-target,row,spans))
    # Give outliers priority. Keep some of the original tempo variation.
    for excess,row,spans in sorted(pending,key=lambda x:-x[0]):
        cap = min(800, int(row['before_ms']*.42), round(excess*.85))
        cut = _splice(pcm,spans,min(budget,cap*_MS))
        if not cut:
            why = '已达到全片精修上限' if budget<80*_MS else '没有可安全拼接的连续低电平段'
            row.update(action='review',reason=row['reason']+'，'+why)
            continue
        a,b = cut
        row.update(action='trim',cut=cut,reason=row['reason']+'，只缩短低电平段')
        budget -= b-a
        report['cuts'].append(cut)
    cuts = report['cuts']
    if not cuts:
        return pcm,events,report
    cuts.sort()
    shifted = _remap(events,rows,cuts)
    pieces = []
    pos = 0
    for a,b in cuts:
        pieces.append(pcm[pos:a])
        pos = b
    pieces.append(pcm[pos:])
    return np.concatenate(pieces), shifted, report
