#!/usr/bin/env python3
"""YouliaoCut — build a verifiable local edit, region by region."""
from __future__ import annotations
from copy import deepcopy
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw, ImageOps
import art
import diagram
import motion
import bridge
import transitions
from runtime_env import activate
import reel
import foley
import dubbing
from bed import draw_bed
from dog import draw_dog
from kitchen import draw_kitchen
from plan import project, plan, quiet_times, captions, write_srt
from voice import prepare

activate()

def local(base,value):
    path=(base/value).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError(f'请使用项目目录内的本地文件 {value}')
    return path

def digest(fp):
    h=hashlib.sha256()
    with fp.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def ff(args):
    return ['ffmpeg','-nostdin','-v','error','-y']+list(map(str,args))

def movie_frames(path,scene,n,fps,preview=False):
    offset=scene.get('video_start',0)
    if not isinstance(offset,(float,int)) or not math.isfinite(offset) or offset<0:
        raise ValueError('video_start 应为非负秒数')
    # Frame conversions happen before piping to ensure fixed byte counts.
    scale=('scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080'
           if scene.get('fit')=='crop' else
           'scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:0x142039')
    vf=f'fps={fps},'+scale+',setsar=1'
    cmd=ff(['-protocol_whitelist','file','-format_whitelist','mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts',
            '-ss',offset,'-threads',2,'-i',path,'-an','-sn','-map','0:v:0','-vf',vf,'-frames:v',n,
            '-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE)
    last=None
    try:
        for j in range(n):
            raw=proc.stdout.read(1920*1080*3)
            if not raw and last is not None:
                if proc.wait()!=0:raise ValueError(f'读取失败 {path.name}')
                if j<n-1 and not preview:
                    print(f'提示 {path.name} 画面不足，末帧延长 {(n-j)/fps:.2f} 秒',file=sys.stderr)
                for _ in range(n-j):yield last.copy()
                return
            if len(raw)!=1920*1080*3:raise ValueError(f'无有效视频帧 {path.name}')
            last=Image.frombytes('RGB',(1920,1080),raw)
            yield last.copy()
        if proc.wait()!=0:raise ValueError('视频解码失败')
    finally:
        proc.stdout.close()
        if proc.poll() is None:proc.terminate()
        proc.wait()

def frames(scene,tm,cues,fps,base,custom,preview=False,*,incoming=None,tail=None,prior=None):
    n=tm['end_frame']-tm['start_frame']
    active=motion.span(tm)
    ks=[int(active*.7)] if preview else range(n)
    kind=scene['kind']
    if kind=='material':
        import mix
        video=mix.sequence(scene,base,fps,ks[0] if preview else 0)
    if kind=='image':
        with Image.open(local(base,scene['image'])) as src:
            pic=ImageOps.exif_transpose(src).convert('RGBA')
            if scene.get('fit')=='crop':
                pic=ImageOps.fit(pic,(1920,1080))
            else:pic.thumbnail((1820,840),Image.Resampling.LANCZOS)
    if kind=='video':
        s=scene.copy()
        if preview and ks[0]>0:
            s['video_start']=scene.get('video_start',0)+ks[0]/fps
        video=movie_frames(local(base,s['video']),s,len(ks),fps,preview)
    for j in ks:
        t=min(j,active)/fps
        p=min(1,j/max(1,active))
        if kind=='material':
            im=next(video)
        elif kind=='video':
            try:im=next(video)
            except ValueError:
                if not preview:raise
                video=movie_frames(local(base,scene['video']),scene,1,fps,True)
                im=next(video)
        elif kind=='diagram':
            if prior and scene.get('bridge') and j<scene['transition_frames']:
                im=bridge.instant(prior[0],scene,j,active,fps,prior[1])
            else:
                im=diagram.render(scene,t,p)
        elif kind in ('bed','dog','kitchen'):
            im=Image.new('RGB',(1920,1080),art.INK)
            func,variant,seconds={'bed':(draw_bed,'light',8.2),'dog':(draw_dog,'door',9.0),'kitchen':(draw_kitchen,'sink',8.0)}[kind]
            func(im,p*seconds,p,scene.get('variant',variant))
            if scene.get('replay') and t<1.38:
                d=ImageDraw.Draw(im)
                d.rounded_rectangle((1500,75,1826,177),49,art.INK)
                for x in (1565,1608):d.polygon([(x,125),(x+38,99),(x+38,151)],art.GOLD)
                art.say(d,(1723,122),'重播',53,art.CREAM,140)
        elif kind in ("daily","feed"):
            im=getattr(reel,kind)(art.skyframe(t),scene,t,p)
        elif kind in custom:
            im=custom[kind](scene,t,p)
        elif kind=='image':
            im=art.skyframe(t)
            im.paste(pic,((1920-pic.width)//2,((1080 if scene.get('fit')=='crop' else 934)-pic.height)//2),pic)
        else:
            im=art.vector(art.skyframe(t,scene.get('palette',0)),scene,t,p)
        fade=scene.get('fade_out',0)
        # Hold the outgoing image *before* captions and channel art are burned in.
        # The supplied tail is only needed when the following shot blends in.
        if tail is not None and j==n-1:
            (Image.new('RGB',im.size,art.OUT) if fade>0 else im).save(tail,compress_level=1)
        if incoming is not None and j<scene['transition_frames']:
            im=transitions.blend(incoming,im,scene['transition'],(j+1)/scene['transition_frames'])
        im=art.overlay(im,scene,cues,(tm['start_frame']+j)/fps)
        if fade>0 and (n-1-j)/fps<fade:
            im=Image.blend(Image.new('RGB',im.size,art.OUT),im,art.ease((n-1-j)/fps/fade))
        yield im
    if kind in ('video','material'):next(video,None)

def render_segment(path,frames_in,height,fps):
    cmd=ff(['-f','rawvideo','-s','1920x1080','-pix_fmt','rgb24','-framerate',fps,'-i','pipe:0',
            '-vf',f'scale=-2:{height}:flags=bicubic:out_color_matrix=bt709,format=yuv420p','-an',
            '-c:v','libx264','-threads','4','-crf','17','-preset','veryfast','-colorspace','bt709',
            '-color_trc','bt709','-color_primaries','bt709','-video_track_timescale','24000',path])
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for im in frames_in:proc.stdin.write(im.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode:raise RuntimeError(f'视频编码失败 {path.name}')

def preview_sheet(samples,out):
    cols=min(3,len(samples))
    rows=math.ceil(len(samples)/cols)
    for first in range(0,rows,14):
        page=Image.new('RGB',(cols*496+20,min(rows-first,14)*314+26),art.OUT)
        d=ImageDraw.Draw(page)
        for i,(s,thumb,tm) in enumerate(samples[first*cols:(first+14)*cols]):
            x,y=20+(i%cols)*496,19+(i//cols)*314
            page.paste(thumb,(x,y))
            art.say(d,(x,y+287),f"{s['number']:02d}   {tm}    {s['kind']}",22,art.PALE,464,'lm')
        name='storyboard.jpg' if not first else f'storyboard-{first//14+1}.jpg'
        page.save(out/name,quality=90,subsampling=0)

def run(path,out,*,mode='auto',height=1080,preview=False,voice=None,custom=None,version='',revisit=None,paced=False,
        doubao_voice='wenrou',doubao_approval=None,credential=None,selection=None,fresh_batch=None,resume_batch=None,listener=None,
        continuous=False,polish=False):
    path=Path(path).resolve()
    if not path.is_file():raise ValueError('找不到输入文件。要把一句选题做成片，请用 youliao 入口，详见 README.md。')
    base=path.parent
    out=Path(out).resolve()
    custom=custom or {}
    data=project(path)
    scenes=plan(data,custom)
    if selection is not None:
        selection[0].original=deepcopy(scenes)
    if any('_media' in s for s in scenes):
        import mix
        mix.activate(scenes,base,pending=selection is not None)
    fps=data['fps']
    for i,s in enumerate(scenes):
        transitions.validate(s,i)
    if height not in (720,1080):raise ValueError('height 需为 720 或 1080')
    for app in ['ffmpeg','ffprobe']:
        if not shutil.which(app):raise RuntimeError('请先安装包含 ffprobe 及 libx264 的 FFmpeg')
    if path.is_relative_to(out):raise ValueError('输出请用独立子目录，不要覆盖输入')
    for val in [data.get('track')]+[s.get(k) for s in scenes for k in ('audio','video','image')]:
        if val and local(base,val).is_relative_to(out):raise ValueError('输出目录与源素材冲突')
    out.mkdir(parents=True,exist_ok=True)
    # Revisions originate in this process. Never execute instructions or paths
    # from a review report, and never synthesize a different take to compare.
    for s in scenes:
        s.pop('review_gain_db',None)
        s.pop('protected',None)
    dub=dubbing.compile_plan(data)
    if revisit is None:
        if mode=='doubao':
            if not dub or voice:
                raise ValueError('豆包配音需要启用智能配音且不能混用系统音色')
            if continuous:
                from continuous import prepare as tell
                timeline,wav=tell(scenes,out,fps,dub,doubao_voice,doubao_approval,
                                  credential,fresh_batch,resume_batch,listener,polish=polish)
            elif dub.get('emotion'):
                import doubao_directed
                timeline,wav=doubao_directed.prepare(scenes,out,fps,dub,doubao_voice,doubao_approval,
                                                     credential,fresh_batch,resume_batch,listener=listener)
            else:
                import doubao
                timeline,wav=doubao.prepare(scenes,out,fps,dub,doubao_voice,doubao_approval,credential)
        elif dub:
            if mode not in ('local','auto') or voice:
                raise ValueError('智能配音只用于本机普通话，请勿同时指定其它声音')
            if listener:
                timeline,wav=listener.local(scenes,out,fps,dub)
            else:
                timeline,wav=dubbing.prepare(scenes,out,fps,dub)
        else:
            timeline,wav=prepare(scenes,base,out,fps,mode,voice,data.get('track'))
        if paced and not continuous:
            import pacing
            timeline=pacing.retime(scenes,timeline,wav,fps)
    else:
        import review
        previous,edits=revisit
        timeline,wav=review.restore(previous,edits,out,scenes,fps)
    for s,tm in zip(scenes,timeline):
        s['transition_frames']=transitions.count(s,fps,motion.span(tm)+1)
    env=quiet_times(wav)
    cues=([captions(s,tm,env,fps) for s,tm in zip(scenes,timeline)] if revisit is None
          else [s['cues'] for s in edits['scenes']])
    if paced and revisit is None and not continuous:
        pacing.sustain(cues,timeline,fps)
    for s,tm,cc in zip(scenes,timeline,cues):
        if s['kind']=='diagram':motion.bind(s,tm,cc,fps)
        if s['kind']=='material':mix.sync(s,tm,cc,fps)
    if selection is not None:
        selector,source,report=selection
        selector.conform(scenes,timeline,cues,fps,base)
        selector.freeze(source,scenes,base,report)
        path.write_text(json.dumps(source,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf-8')
    bridge.resolve(scenes,timeline,fps)
    if paced:
        import soundstage
        mixed=soundstage.mix(wav,scenes,timeline,cues,fps,enhanced=bool(dub))
    else:
        mixed=wav if mode=="silent" else foley.mix(wav,scenes,timeline,fps)
    full=[row for section in cues for row in section]
    if not full or any(r['start']>=r['end'] for r in full) or any(a['end']>b['start'] for a,b in zip(full,full[1:])):
        raise ValueError('字幕时间异常，请检查文案长度、marks 与音源')
    write_srt(full,out/'subtitles.srt')
    info=dict(title=data['title'],fps=fps,frames=timeline[-1]['end_frame'],height=height,
              scenes=[dict(s,**{'timing':tm,'cues':c}) for s,tm,c in zip(scenes,timeline,cues)])
    (out/'timeline.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    cover=dict(kind='cover',heading=data['title'],channel=data['channel'],sub=data.get('tagline',''))
    if data.get('cover_lines'):cover['lines']=data['cover_lines']
    if data.get('cover_draw'):
        cover.update(kind='diagram',draw=data['cover_draw'],bg=data.get('cover_bg') or '#15213D')
        diagram.validate(cover)
        im=diagram.render(cover,1,1)
    else:
        im=art.vector(art.skyframe(1),cover,1,1)
    art.overlay(im,cover,[],0).save(out/'cover.jpg',quality=96,subsampling=0)
    samples=[]
    cache=out/'.segments'
    cache.mkdir(exist_ok=True)
    parts=[]
    media_digests={}
    signature=''.join(digest(Path(__file__).parent/n) for n in ('cut.py','art.py','plan.py','dog.py','bed.py','kitchen.py','reel.py','diagram.py','transitions.py','bridge.py','motion.py','mix.py','media_render.py'))+digest(art.TYPE)+version
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        scratch=Path(tmp)
        for i,(s,tm,cc) in enumerate(zip(scenes,timeline,cues)):
            kind=s['kind']
            frame=next(frames(s,tm,cc,fps,base,custom,True))
            a=int(tm['start_frame']/fps)
            samples.append((s,frame.resize((480,270),Image.Resampling.LANCZOS),f'{a//60:02d}:{a%60:02d}'))
            if preview:continue
            key=signature+json.dumps([{k:v for k,v in s.items() if k!='effects'},tm,cc,fps,height],sort_keys=True)
            if kind in ('image','video'):
                source=local(base,s[kind])
                if source not in media_digests:media_digests[source]=digest(source)
                key+=media_digests[source]
            previous=prior=None
            if s.get('bridge'):
                prior=(scenes[i-1],motion.span(timeline[i-1]))
                key+=json.dumps(prior,sort_keys=True)
            elif s['transition_frames']:
                previous=(cache/parts[-1]).with_suffix('.png')
                key+=digest(previous)
            dst=cache/(hashlib.sha256(key.encode()).hexdigest()[:32]+'.mp4')
            tail=dst.with_suffix('.png') if i+1<len(scenes) and scenes[i+1]['transition_frames'] and not scenes[i+1].get('bridge') else None
            ready=dst.exists() and (tail is None or tail.exists())
            print(f"{s['number']:02d}/{len(scenes)}   {kind}   "+('复用' if ready else '渲染'),flush=True)
            if not ready:
                seg=scratch/'segment.mp4'
                incoming=None
                if previous is not None:
                    with Image.open(previous) as src:
                        incoming=src.convert('RGB')
                png=scratch/'tail.png' if tail is not None else None
                render_segment(seg,frames(s,tm,cc,fps,base,custom,incoming=incoming,tail=png,prior=prior),height,fps)
                if png is not None:png.replace(tail)
                seg.replace(dst)
            parts.append(dst.name)
        preview_sheet(samples,out)
        if not preview:
            index=scratch/'merge.txt'
            index.write_text(''.join(f"file '../.segments/{x}'\n" for x in parts),encoding='utf-8')
            film=scratch/'film.mp4'
            # Some FFmpeg builds emit non-finite samples normalizing very short silence.
            af='loudnorm=I=-16:TP=-1.6:LRA=9' if info['frames']>=fps*3 and max(env,default=0)>20 else 'anull'
            # loudnorm emits 100 ms blocks on some FFmpeg builds. Preserve the exact frame duration.
            samples=round(info['frames']*48000/fps)
            af+=f',aresample=48000,apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB'
            subprocess.run(ff(['-f','concat','-safe','0','-i',index,'-i',mixed,'-map','0:v:0','-map','1:a:0',
                               '-c:v','copy','-af',af,'-ar',48000,
                               '-c:a','aac','-b:a','160k','-movie_timescale',24000,'-movflags','+faststart',film]),check=True)
            result=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(film)]))
            video,audio=result['streams'][:2]
            if int(video['nb_frames'])!=info['frames'] or abs(float(audio['duration'])-info['frames']/fps)>.035:
                raise RuntimeError('复核总帧数或音画时长未通过')
            transitions.review(film,info,out)
            film.replace(out/'film.mp4')
    print(f"{'预览' if preview else '成片'}  {info['frames']/fps:.2f} 秒，{len(full)} 条字幕  →  {out}")
    return info

def main():
    cli=argparse.ArgumentParser(description='输入一份逐行稿或 JSON，生成分镜、字幕和可播放的横屏视频。')
    cli.add_argument('input',type=Path)
    cli.add_argument('-o','--output',default='build',type=Path)
    cli.add_argument('--height',type=int,choices=[720,1080],default=1080)
    cli.add_argument('--mode',choices=['auto','local','say','silent'],default='auto')
    cli.add_argument('--voice',help='macOS 系统音色名')
    cli.add_argument('--preview',action='store_true',help='只做分镜样张、字幕、音轨、封面和时间线')
    args=cli.parse_args()
    try:run(args.input,args.output,mode=args.mode,voice=args.voice,height=args.height,preview=args.preview)
    except (ValueError,TypeError,KeyError,RuntimeError,OSError,subprocess.SubprocessError) as err:
        cli.exit(1,f'无法完成剪辑：{err}\n')
if __name__=='__main__':main()
