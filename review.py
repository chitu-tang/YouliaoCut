"""Local post-export review. A revision is only accepted after a second film passes."""
from __future__ import annotations
from array import array
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

import cut
import diagram
import motion
import review_motion
import review_sound
import review_visual
import review_pixels
import review_view
import visual

MODULES = {'sound':review_sound, 'motion':review_motion, 'visual':review_visual, 'pixels':review_pixels}
LIMIT = 2


def _save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)+'\n',
                    encoding='utf-8')


def _paths(nodes, path=()):
    for k,node in enumerate(nodes):
        if node['op']=='use':
            yield [*path,k]
        elif node['op']=='group':
            yield from _paths(node['children'], (*path,k))


def _inspect(data, info, folder):
    # Pass trusted protection paths, not a field supplied in the storyboard.
    source,_=visual.design(data)
    work=deepcopy(info)
    for scene,raw in zip(work['scenes'],source['scenes']):
        scene['protected']=list(_paths(raw.get('draw',[]))) if scene['kind']=='diagram' else []
    found={}
    for domain,module in MODULES.items():
        for item in module.inspect(work,folder):
            key=domain+':'+item['key']
            if key in found:
                raise ValueError('审片记录位置重复 '+key)
            if not 0<=item['frame']<info['frames']:
                raise ValueError('审片记录的帧号超出成片')
            found[key]=dict(item,key=key,domain=domain)
    return work,found


def _level(src,dst,scenes,fps):
    """Bounded gain only on local synthetic speech, never re-record the voice."""
    if not any(s.get('review_gain_db') for s in scenes):
        shutil.copyfile(src,dst)
        return
    with wave.open(str(src),'rb') as w, wave.open(str(dst),'wb') as out:
        if w.getsampwidth()!=2 or w.getnchannels()!=1:raise ValueError('只支持单声道 PCM16')
        out.setparams(w.getparams())
        rate=w.getframerate()
        for scene in scenes:
            tm=scene['timing']
            db=scene.get('review_gain_db',0)
            if not -6<=db<=6 or db and tm['mode'] not in ('local','say','doubao'):
                raise ValueError('不允许自动调整本段音量')
            stop=round(tm['end_frame']*rate/fps)
            data=w.readframes(stop-w.tell())
            if db:
                samples=array('h',data)
                if sys.byteorder!='little':samples.byteswap()
                factor=10**(db/20)
                if any(abs(x*factor)>32767 for x in samples):
                    raise ValueError('调整后有削波风险')
                samples=array('h',(round(x*factor) for x in samples))
                if sys.byteorder!='little':samples.byteswap()
                data=samples.tobytes()
            out.writeframesraw(data)
        if w.tell()!=w.getnframes():raise ValueError('旁白长度异常')


def restore(previous, edits, out, scenes, fps):
    """Apply an in-memory candidate to a fresh expansion with fresh bridge candidates."""
    if len(scenes)!=len(edits['scenes']) or fps!=edits['fps']:
        raise ValueError('返修与原分镜不匹配')
    for shot,after in zip(scenes,edits['scenes']):
        if shot['kind']=='diagram':
            shot['draw']=deepcopy(after['draw'])
            diagram.validate(shot)
        if 'review_gain_db' in after:shot['review_gain_db']=after['review_gain_db']
    wav=out/'narration.wav'
    _level(previous/'narration.wav',wav,edits['scenes'],fps)
    return [s['timing'] for s in edits['scenes']],wav


def _edit(base, jobs):
    trial=deepcopy(base)
    for domain,module in MODULES.items():
        items=[v for v in jobs if v['domain']==domain]
        if not items:continue
        module.repair(trial,deepcopy(items))
        if domain=='sound':
            for scene in trial['scenes']:
                if scene['kind']=='diagram':
                    motion.bind(scene,scene['timing'],scene['cues'],trial['fps'])
    return trial


def _guard(original, trial):
    """Preserve text, voice timing, asset fingerprints, speech bounds and follow targets."""
    if (trial['frames'],trial['fps'],len(trial['scenes']))!=(
            original['frames'],original['fps'],len(original['scenes'])):
        raise ValueError('返修不可改变时基或镜头数')
    for a,b in zip(original['scenes'],trial['scenes']):
        if any(a.get(k)!=b.get(k) for k in ('text','number','timing','channel','kind')):
            raise ValueError('返修不可改动原话、署名或镜头边界')
        for key in ('name','src','dst'):
            if a.get('bridge',{}).get(key)!=b.get('bridge',{}).get(key):
                raise ValueError('返修改变了跟随主体')
        ca,cb=a['cues'],b['cues']
        if ([x['text'] for x in ca]!=[x['text'] for x in cb] or
            ca[0]['start']!=cb[0]['start'] or ca[-1]['end']!=cb[-1]['end'] or
            any(x['end']!=y['start'] for x,y in zip(cb,cb[1:])) or
            any(x['end']<=x['start'] for x in cb)):
            raise ValueError('返修不可丢字、改字、跨镜或造成字幕交叠')
        expected=a
        if a.get('protected') and ca!=cb:
            # Only a cue-derived window can legitimately change inside artwork.
            expected=deepcopy(a)
            motion.bind(expected,a['timing'],cb,trial['fps'])
        for path in a.get('protected',[]):
            if review_motion.node_at(expected,path)['children']!=review_motion.node_at(b,path)['children']:
                raise ValueError('返修不可更改原画内部结构')


def _judge(first, proposed, after):
    """Any new issue, remaining target or severity regression blocks that shot."""
    bad=set()
    rank=dict(info=0,warn=1,error=2)
    for key,row in after.items():
        old=first.get(key)
        if (not old or key in proposed or old['code']!=row['code'] or
                rank[row['severity']]>rank[old['severity']]):
            bad.add(row['shot'])
    return bad


def _changes(original, final):
    def diff(a,b,parts):
        if a==b:return
        if isinstance(a,dict) and isinstance(b,dict):
            for k in sorted(set(a)|set(b)):
                yield from diff(a.get(k),b.get(k),parts+[k])
        elif isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
            for k,(x,y) in enumerate(zip(a,b)):
                yield from diff(x,y,parts+[k])
        else:
            yield dict(path=parts,before=a,after=b)
    return list(diff(original,final,[]))


def process(data,folder,info,technical,verify,*,mode):
    """A private scratch build is swapped in only after validation and re-inspection."""
    if mode not in ('auto','report'):raise ValueError('未知审片模式')
    media=folder/'build'
    store=folder/'review'
    store.mkdir()
    for src,name in [('film.mp4','initial.mp4'),('timeline.json','initial.json'),
                     ('subtitles.srt','initial.srt'),('narration.wav','initial.wav')]:
        shutil.copyfile(media/src,store/name)
    print('正在检查初版的声音、字幕、动作和画面…',flush=True)
    base,first=_inspect(data,info,media)
    selected=folder/'selected.json'
    directed=selected.exists() and data.get('pacing',{}).get('mode')=='auto'
    locked={i for i,s in enumerate(data['scenes'],1) if s.get('beat',{}).get('lock')} if directed else set()
    pending={k:v for k,v in first.items() if v['fix'] and mode=='auto' and v['shot'] not in locked}
    attempts=[]
    accepted=set()
    attempted=set()
    final,checked,remaining=info,technical,first
    for n in range(1,LIMIT+1):
        if not pending:break
        print(f'第 {n} 轮尝试调整 {len(pending)} 项，保留初版。',flush=True)
        record=dict(number=n,requested=list(pending),accepted=False)
        attempts.append(record)
        attempted.update(pending)
        with tempfile.TemporaryDirectory(dir=folder.parent) as work:
            dest=Path(work)/'build'
            try:
                trial=_edit(base,pending.values())
                _guard(base,trial)
                # Cache entries are content-addressed, including the preceding frame/bridge.
                shutil.copytree(media/'.segments',dest/'.segments')
                staged=cut.run(selected if selected.exists() else folder/'project.json',
                               dest,height=info['height'],revisit=(media,trial),paced=directed)
                _guard(base,staged)
                test=verify(dest,staged)
                _,post=_inspect(data,staged,dest)
                bad=_judge(first,pending,post)
                record.update(sha256=test['sha256'],findings=list(post.values()),blocked_shots=sorted(bad))
                if bad:
                    record['reason']='出现新提示或问题仍在，撤回相关镜头'
                    fewer={k:v for k,v in pending.items() if v['shot'] not in bad}
                    if len(fewer)==len(pending):break
                    pending=fewer
                    continue
                if test['sha256']==technical['sha256']:
                    record['reason']='实际成片没有变化，保留初版'
                    break
            except (RuntimeError,ValueError,OverflowError,subprocess.SubprocessError,wave.Error,OSError) as exc:
                record['reason']='候选未通过检查，已保留初版。'+type(exc).__name__
                print(record['reason'],str(exc)[:200])
                break
            record['accepted']=True
            media.rename(Path(work)/'original')
            dest.rename(media)
            accepted=set(pending)
            final,checked,remaining=staged,test,post
            break
    issues=[]
    for key,row in first.items():
        item=dict(row)
        if key not in remaining:
            item['status']='fixed'
            item['after_message']='成片复检已不再触发此项'
            if key not in accepted:item['fix']='同镜其它调整后消失，未单独修改'
        else:
            item['status']='reverted' if key in attempted and key not in accepted else 'open'
            item['after_message']=remaining[key]['message']
        issues.append(item)
    summary=dict(mode=mode,found=len(first),fixed=len(first)-len(remaining),
                 open=len(remaining),reverted=sum(x['status']=='reverted' for x in issues),
                 attempts=len(attempts),changed=bool(accepted))
    report=dict(summary=summary,initial=technical,final_sha256=checked['sha256'],
                scope=dict(decoded_frames=final['frames'],shots=len(final['scenes']),
                           captions=checked['captions'],recognizes_pronunciation=False),
                issues=issues,attempts=attempts,remaining=list(remaining.values()),
                changes=_changes(info,final))
    review_view.write(folder,report,info,final)
    _save(folder/'review.json',report)
    print(f"审片发现 {summary['found']} 项，复检消除 {summary['fixed']} 项，仍需核看 {summary['open']} 项。")
    return final,checked,summary
