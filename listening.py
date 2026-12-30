"""Review first takes on-device before cutting pictures. Never edit a voiced sample."""
from __future__ import annotations

import base64
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import wave

import dubbing
import ear
import retake

RATE=ear.RATE


@dataclass
class Take:
    pcm: object
    detail: dict
    words: list | None = None
    report: dict | None = None
    mood: dict | None = None


def _audio(path,pcm):
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','NONE'))
        w.writeframes(pcm.tobytes())


def _goals(direction):
    target=direction['emotion']
    if re.search('惊喜|惊讶|好奇|意外|诧异',target):return {'惊讶','开心'}
    if re.search('欢|高兴|开心|愉快|兴奋|期待',target):return {'开心','惊讶'}
    if re.search('伤心|哀伤|难过|悲伤',target):return {'悲伤'}
    if re.search('生气|愤怒',target):return {'愤怒'}
    if re.search('恐惧|害怕',target):return {'恐惧'}
    return set()


def _sentences(text,take,model):
    """Use actual word boundaries. Avoid estimating text offsets in local audio."""
    if not take.report.get('aligned') or not take.words:
        return []
    import unicodedata
    def letters(s):
        return re.findall(r'[^\W_]',unicodedata.normalize('NFKC',s))
    pos=0
    walls={}
    for word,a,b in take.words:
        walls.setdefault(pos,{})['a']=a
        pos+=len(letters(word))
        walls.setdefault(pos,{})['b']=b
    chunks=re.findall(r'[^。！？!?]+[。！？!?]*',text)
    if not 2<=len(chunks)<=10:return []
    result=[]
    pos=0
    for sentence in chunks:
        first=walls.get(pos,{}).get('a')
        pos+=len(letters(sentence))
        last=walls.get(pos,{}).get('b')
        if first is None or last is None or last-first<.6:continue
        a,b=round(first*RATE),min(len(take.pcm),round(last*RATE))
        prediction=model.predict(take.pcm[a:b])
        result.append(dict(text=sentence,start=first,end=b/RATE,label=prediction['label'],
                           confidence=prediction['confidence'],consistent=prediction['consistent']))
    return result


def _conflict(take,direction):
    # A coarse class is a reason to listen, not evidence of synthesis.
    mood=take.mood
    goals=_goals(direction)
    if not (mood and goals and mood['confidence']>=.70 and mood.get('consistent',True)):
        return False
    if mood['label'] in goals | {'中性','其他','未知'}:
        return False
    return True


def _inspect(take,item,model):
    text=''.join(g['text'] for g in item['groups'])
    direction=item['direction']
    take.report=ear.inspect(take.pcm,text,direction,take.words)
    if model is not None:
        take.mood=model.predict(take.pcm)
        take.mood['sentences']=_sentences(text,take,model)
        if _conflict(take,direction):
            mood=take.mood
            # Point to an actual sentence when it supports the whole-take warning.
            part=next((x for x in reversed(mood['sentences']) if x['label']==mood['label']
                       and x['consistent'] and x['confidence']>=.70),None)
            take.report['findings'].append(dict(code='mood',level='review',
                start=part['start'] if part else 0.,end=part['end'] if part else round(len(take.pcm)/RATE,4),
                excerpt=part['text'] if part else text,
                reason=f"目标「{direction['emotion']}」，模型更偏「{mood['label']}」。轻声、字调和多重情绪会误导分类，单凭此项不重录。"))
    return take


def _clock(t,cuts):
    p=round(t*RATE)
    return round((p-sum(max(0,min(p,b)-a) for a,b in cuts))/RATE,6)


def _repair(take,item,model):
    fixed,deleted=ear.repair(take.pcm,take.report)
    if not deleted:return take,[]
    detail=deepcopy(take.detail)
    detail['marks']=[_clock(t,deleted) for t in detail['marks']]
    marks=detail['marks']+[len(fixed)/RATE]
    if any(a>=b for a,b in zip(marks,marks[1:])):
        return take,[]
    for phrase in detail['phrases']:
        for field in ('start','end'):phrase[field]=_clock(phrase[field],deleted)
    words=[(w,_clock(a,deleted),_clock(b,deleted)) for w,a,b in take.words]
    trial=_inspect(Take(fixed,detail,words),item,model)
    if (not trial.report['aligned'] or ear.score(trial.report)>=ear.score(take.report)
            or _new_risks(take,trial)):
        return take,[]
    return trial,deleted


def _new_risks(old,new):
    def issues(t):
        return Counter(f['code'] for f in t.report['findings'] if f['level']!='review')
    def long_pause(t):
        return any(f['code']=='pause' for f in t.report['findings'])
    return bool(issues(new)-issues(old)) or (long_pause(new) and not long_pause(old))


def _choose(old,new,direction):
    if 'voice_id' in old.detail and (not new.report['aligned'] or new.detail.get('alignment')=='estimated'):
        return False,'候选的字词对齐不足'
    if not .72<=len(new.pcm)/len(old.pcm)<=1.35:
        return False,'候选时长偏离原镜过多'
    if _new_risks(old,new):
        return False,'候选引入新的节奏或语气问题'
    for t in (old,new):
        if 'rms_dbfs' not in t.report['metrics']:
            return False,'缺乏可比较的有效人声'
    if abs(old.report['metrics']['rms_dbfs']-new.report['metrics']['rms_dbfs'])>4.5:
        return False,'候选响度与原镜相差超过 4.5 dB'
    if _conflict(new,direction) and not _conflict(old,direction):
        return False,'候选出现新的情绪分类冲突，保留原版供复听'
    # Crossing a threshold by a few cents is not convincing. Require a
    # measured improvement, not a missing pitch track or fewer usable gaps.
    before,after=old.report['metrics'],new.report['metrics']
    codes={f['code'] for f in old.report['findings'] if f['level']=='retake'}
    if 'split' in codes:
        for f in old.report['findings']:
            if f['code']!='split':continue
            key=f.get('excerpt')
            # No credit for an equally long pause whose alignment merely drifted.
            if any(g['ms']>=round(1000*(f['end']-f['start']))-40 and
                   (g.get('excerpt')==key or g['kind']=='uncertain')
                   for g in new.report.get('gaps',[])):
                return False,'无法确认句中断口已经缩短'
    if 'rise' in codes:
        delta=after.get('tail_vs_median_st')
        if delta is None or delta < -1 or delta-before['tail_vs_median_st']<1.25:
            return False,'没有测到足够明确的问句尾音改善'
    if 'soft' in codes:
        delta=after.get('closing_vs_opening_db')
        if delta is None or delta>-1 or before['closing_vs_opening_db']-delta<2:
            return False,'没有测到足够明确的收轻变化'
    if 'flat' in codes and after.get('pitch',{}).get('span_st',0)<2.5:
        return False,'音高变化仍不足或无法确认'
    if 'rush' in codes and after.get('units_per_second',99)>6.7:
        return False,'语速仍然偏快'
    if ear.score(old.report)-ear.score(new.report)<.35:
        return False,'同一表演目标下，证据不足以确认改善'
    return True,'同一表演目标下问题减轻，未发现新的明显问题'


def _priority(take):
    if not any(f['level']=='retake' for f in take.report['findings']):
        return 0.
    # Two independent signals rank ahead of the same acoustic signal alone.
    return ear.score(take.report)+.25*any(f['code']=='mood' for f in take.report['findings'])


class Listener:
    def __init__(self,limit=0,mood=False):
        self.limit=limit
        self.model=None
        self.rows=[]
        if mood:
            import mood_model
            self.model=mood_model.Model()
        print('本机审听 · '+('语音情绪模型与声学复检' if mood else '声学复检')+f' · 重配上限 {limit} 镜',flush=True)

    @staticmethod
    def decode(item,plan,entry,source):
        import doubao_timing
        import doubao_directed
        audio=base64.b64decode(entry['mp3'],validate=True)
        alignment=entry['alignment']
        pcm,detail=doubao_timing.perform(audio,alignment,item,plan['name'],plan['voice'])
        d=item['direction']
        detail.update(style='情绪导演',direction=d,reason=d['instruction'],
            take=dict(source=source,batch=plan['batch'],model=doubao_directed.MODEL,
                      voice_id=plan['voice'],**{k:entry[k] for k in ('request_id','audio_sha256','created_utc')}))
        detail['phrases'][0].update(tone=d['emotion'],speed=d['speed'])
        words=[]
        for event in alignment:
            if not isinstance(event,dict) or not isinstance(event.get('words'),list):
                words=[]
                break
            for word in event['words']:
                if isinstance(word,dict) and isinstance(word.get('word'),str) and re.search(r'[^\W_]',word['word']):
                    words.append((word.get('word'),word.get('startTime'),word.get('endTime')))
        return Take(pcm,detail,words or None)

    @staticmethod
    def _speak(item,engine,config):
        pcm,detail=dubbing.perform(engine,config,item)
        detail.update(direction=item['direction'],take=dict(source='local',
            model=detail['engine'],audio_sha256=hashlib.sha256(pcm.tobytes()).hexdigest()))
        return Take(pcm,detail)

    def local(self,scenes,out,fps,config):
        from voice_model import Engine
        engine=Engine()
        first=[self._speak(item,engine,config) for item in config['items']]
        return self.finish(scenes,out,fps,config,first,engine=engine)

    def finish(self,scenes,out,fps,config,primary,alternates=None,key=None,*,engine=None,continuous=False):
        if continuous and (self.limit or alternates or engine):
            raise ValueError('整篇连读只审听，不逐镜替换声音')
        if len(primary)!=len(scenes) or len(primary)!=len(config['items']):
            raise ValueError('审听初配与镜头数量不一致')
        items=config['items']
        root=Path(out).parent/'listening'
        root.mkdir()
        trials={}
        for i,(first,item) in enumerate(zip(primary,items),1):
            _inspect(first,item,self.model)
            trials[i]=(first,[]) if continuous else _repair(first,item,self.model)
            for f in first.report['findings']:
                print(f"审听 {i:02}  {f['reason']}",flush=True)
        rank=sorted((i for i,(take,_) in trials.items() if _priority(take)>0),
                    key=lambda i:-_priority(trials[i][0]))
        selected=retake.select(alternates,rank) if alternates else rank[:self.limit]
        finished=[]
        for i,(first,item,scene) in enumerate(zip(primary,items,scenes),1):
            best,deleted=trials[i]
            d=item['direction']
            row=dict(shot=i,text=scene['text'],emotion=d['emotion'],instruction=d['instruction'],
                     findings=first.report['findings'],initial=first.report,
                     source=first.detail['take']['source'],original_take=deepcopy(first.detail['take']),
                     candidate_source=None,candidate=None,mood=first.mood,actions=[],result='kept')
            def save(kind,pcm):
                path=root/f'{i:03}-{kind}.wav'
                _audio(path,pcm)
                return path.relative_to(root.parent).as_posix()
            row['before']=save('before',first.pcm)
            decision='无需改动' if not row['findings'] else '保留原读法，建议结合上下句复听'
            if continuous:
                decision='整篇连读保留原声，建议连听上下句' if row['findings'] else '沿用整篇原声'
            if continuous and first.detail['take'].get('polished'):
                decision='此处对照为停连处理后的分镜，未再逐镜改音。原声与精修请到停连台对听。'
            if deleted:
                row['result']='fixed'
                decision='缩短句中多余空白，未剪动有声字'
            if i in selected and i in rank:
                alternative=retake.alternate(scene['text'],d)
                alt_item=dict(item,direction=alternative)
                print(f'仅尝试重配第 {i:02} 镜，原稿和音色不变。',flush=True)
                if alternates:
                    if alternates['lines'][i-1]!=(scene['text'],alternative):
                        raise ValueError('备用指令发生变化，停止提交')
                    entry,source=retake.fetch(alternates,i,key)
                    try:
                        candidate=self.decode(alt_item,alternates,entry,source)
                    except ValueError:
                        # The service returned audio. Keep its receipt, never repeat a
                        # request just because its optional result failed local QC.
                        candidate=None
                        row.update(candidate_source=source,alternative=alternative,
                                   candidate_take={k:entry[k] for k in ('audio_sha256','request_id','created_utc')})
                elif engine is not None:
                    candidate=self._speak(alt_item,engine,config)
                else:
                    raise ValueError('缺少重配授权清单')
                if candidate is None:
                    accepted,reason=False,'备选录音未通过本机解码或发声检查，已保留请求记录，未重发'
                else:
                    # Always judge both versions against the ORIGINAL acting target.
                    _inspect(candidate,item,self.model)
                    accepted,reason=_choose(best,candidate,d)
                    row.update(candidate=save('candidate',candidate.pcm),
                               candidate_source=candidate.detail['take']['source'],
                               candidate_take=deepcopy(candidate.detail['take']),
                               candidate_review=candidate.report,candidate_mood=candidate.mood,
                               candidate_findings=candidate.report['findings'],
                               alternative=alternative)
                if accepted:
                    best,deleted=candidate,[]
                    row['result']='accepted'
                    decision='采用重配。'+reason
                else:
                    row['result']='fixed' if deleted else 'reverted'
                    decision='退回候选。'+reason
                if engine is None:
                    row['actions'].append('尝试重配。'+alternative['instruction'])
                else:
                    row['actions'].append(f"本机连读改用 {alternative['speed']:.3f} 倍语速指令重试。")
            elif i in rank and not continuous:
                row['actions'].append('未在本次重配范围内，保留供复听。')
            removed=round(sum(b-a for a,b in deleted)*1000/RATE)
            if deleted:row['actions'].append(f'仅剪短 {removed} 毫秒低电平，已重算字幕时间。')
            row.update(removed_ms=removed,removed_samples=deleted,after=save('after',best.pcm),
                       remaining=best.report['findings'],final=best.report,final_mood=best.mood,
                       decision=decision)
            best.detail['take'].update(edited_pcm_sha256=best.report['pcm_sha256'],
                                       removed_samples=deleted,retake=row['result']=='accepted')
            self.rows.append(row)
            print(f'定稿 {i:02}  {decision}',flush=True)
            finished.append((best.pcm,best.detail))
        if continuous:
            return
        sequence=iter(finished)
        return dubbing.prepare(scenes,out,fps,config,performer=lambda _:next(sequence))

    def publish(self,folder,info,preview):
        import listening_desk
        if not self.rows or len(self.rows)!=len(info['scenes']):raise ValueError('缺少审听记录')
        with wave.open(str(folder/'build/narration.wav'),'rb') as src:
            for row,scene in zip(self.rows,info['scenes']):
                clock=scene['timing']
                a=clock['start_frame']/info['fps']
                b=clock['end_frame']/info['fps']
                row.update(start=a,end=b)
                src.setpos(round(a*RATE))
                data=src.readframes(round(clock['speech_end']*RATE)-src.tell())
                if hashlib.sha256(data).hexdigest()!=row['final']['pcm_sha256']:
                    if 'review_gain_db' not in scene:
                        raise ValueError('旁白与审听定稿不一致，请检查剪辑')
                    row['actions'].append('审片另调增益，请连画面复听。')
        stats=dict(shots=len(self.rows),flagged=sum(bool(x['findings']) for x in self.rows),
                   retakes=sum(bool(x['candidate_source']) for x in self.rows),
                   new_api=sum(x['source']=='api' for x in self.rows)+sum(x['candidate_source']=='api' for x in self.rows),
                   **{k:sum(x['result']==k for x in self.rows) for k in ('kept','fixed','accepted','reverted')})
        if info['scenes'][0]['timing'].get('continuous'):
            stats.update(continuous=True,new_api=int(self.rows[0]['source']=='api'))
        if info['scenes'][0]['timing'].get('polished'):
            stats['polished']=True
            print('下列审听针对停连处理后的旁白。整篇删减统计见停连记录。')
        print(f"智能审听    提示 {stats['flagged']} 镜    缩短空白 {stats['fixed']} 镜    重配 {stats['retakes']} 镜    采用重配 {stats['accepted']} 镜")
        engine=info['scenes'][0]['timing']['delivery']['engine']
        listening_desk.write(folder,dict(title=info['title'],engine=engine,preview=preview,
            summary=stats,shots=self.rows,mood_model='emotion2vec+ base' if self.model else None))
        return stats
