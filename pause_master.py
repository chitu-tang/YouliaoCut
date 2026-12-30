"""Keep both masters. Only an edit decision list can change narration."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import wave

import story_clock
from voice_model import RATE


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _save(folder, report):
    (folder/'停连记录.json').write_text(
        json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)+'\n', encoding='utf-8')


def replay(raw, cuts):
    """Reproduce a candidate using only retained PCM16 samples in source order."""
    pos, chunks = 0, []
    for a,b in cuts:
        if type(a) is not int or type(b) is not int or not pos < a < b < len(raw)//2:
            raise ValueError('停连删减区间重叠、倒序或越界')
        chunks.append(raw[2*pos:2*a])
        pos = b
    chunks.append(raw[2*pos:])
    return b''.join(chunks)


def _verify(raw, edited, report):
    if [p['cut'] for p in report['pauses'] if p.get('cut')] != report['cuts']:
        raise ValueError('停连决策与实际删减不一致')
    if replay(raw, report['cuts']) != edited:
        raise ValueError('停连处理改变了删减区间以外的声音')
    removed = 0
    for p in report['pauses']:
        if p.get('cut'):
            a,b = p['cut']
            if (p['action']!='trim' or p['start'] is None or p['end'] is None or
                    a < round(p['start']*RATE) or b > round(p['end']*RATE)):
                raise ValueError('删减未落在确认的字间空隙')
            removed += b-a
        elif p['action']=='trim':
            raise ValueError('缺少停连剪点')
    if len(raw)-len(edited)!=removed*2:
        raise ValueError('停连总时长不一致')


def _rollback(report, message):
    for p in report['pauses']:
        if p.get('cut') or p['action']=='trim':
            p.update(action='review',cut=None,reason=message)
        p.update(after_ms=p['before_ms'],edited_start=p['start'],edited_end=p['end'])
    report['cuts'] = []
    report['warnings'].append(message)


def prepare(folder, pcm, events, config, scenes, fps, take, direction):
    import pause_edit
    items = config['items']
    raw = pcm.tobytes()
    baseline = story_clock.map_story(pcm,events,items,fps)
    candidate,alignment,report = pause_edit.optimize(
        pcm.copy(),deepcopy(events),items,scenes,config['style'],instruction=direction['instruction'])
    try:
        _verify(raw,candidate.tobytes(),report)
        rows = story_clock.map_story(candidate,alignment,items,fps)
        # A picture or subtitle must not lose a reliable anchor because of an edit.
        if any(a['alignment']=='word' and b['alignment']!='word' for a,b in zip(baseline,rows)):
            raise ValueError('精修后部分字时失去定位')
    except ValueError as exc:
        _rollback(report, f'已退回整篇原声。{exc}')
        candidate,rows = pcm,baseline
    with wave.open(str(folder/'原声.wav'),'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','NONE'))
        w.writeframes(raw)
    report.update(rate=RATE,original_samples=len(pcm),edited_samples=len(candidate),
                  removed_samples=len(pcm)-len(candidate),
                  removed_ms=round((len(pcm)-len(candidate))*1000/RATE),
                  original_pcm_sha256=_sha(raw),edited_pcm_sha256=_sha(candidate.tobytes()),
                  source=take['source'],new_api=int(take['source']=='api'),verified=False)
    _save(folder,report)
    print(f"智能停连    复核 {len(report['pauses'])} 处    剪短 {len(report['cuts'])} 处"
          f"    合计 {report['removed_ms']} 毫秒    未追加合成")
    for p in report['pauses']:
        if p['action']!='keep':
            print(f"第 {p['shot']} 镜    {p['left']}｜{p['right']}    {p['reason']}")
    for note in report['warnings']:
        print('复听提示', note)
    return candidate,rows,report


def publish(folder, info, preview, story, edited):
    import pause_desk
    report = json.loads((folder/'停连记录.json').read_bytes())
    with wave.open(str(folder/'原声.wav'),'rb') as stream:
        if (stream.getframerate(),stream.getnchannels(),stream.getsampwidth())!=(RATE,1,2):
            raise ValueError('原声格式已变')
        raw = stream.readframes(stream.getnframes())
    if not (_sha(raw)==story['original_pcm_sha256']==report['original_pcm_sha256']
            and len(raw)//2==report['original_samples']==story['original_samples']
            and _sha(edited)==report['edited_pcm_sha256']==story['pcm_sha256']
            and len(edited)//2==report['edited_samples']==story['pcm_samples']
            and (len(raw)-len(edited))//2==report['removed_samples']==story['removed_samples']):
        raise ValueError('停连记录与整篇原声或定稿不一致')
    _verify(raw,edited,report)
    report['verified']=True
    _save(folder,report)
    pause_desk.write(folder,info,preview)
    return dict(polished=True,edits_verified=True,unchanged=not report['cuts'],
                cuts=report['cuts'],removed_ms=report['removed_ms'])
