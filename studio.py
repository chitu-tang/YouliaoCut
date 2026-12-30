"""YouliaoCut — one spoken idea, a visual plan, local sound, and a checked cut."""
from __future__ import annotations
import argparse
from array import array
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

from PIL import Image, ImageDraw
import art
import branding
import cut
import diagram
import director
import editorial
import growth
import rhythm
import pacing
import dubbing
import plan
import visual
import mix

VERSION='0.16.0'
ROOT=Path(__file__).resolve().parent


def write_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def sheets(data,out):
    """Review first, middle and last positions. Keep diagram lettering free of subtitles."""
    drawings=[(n,s) for n,s in enumerate(data['scenes'],1) if s.get('kind')=='diagram' or 'draw' in s]
    for page in range(0,len(drawings),6):
        subset=drawings[page:page+6]
        image=Image.new('RGB',(1500,18+len(subset)*322),art.OUT)
        d=ImageDraw.Draw(image)
        for row,(idx,scene) in enumerate(subset):
            for j,f in enumerate((.04,.5,.96)):
                one=diagram.render(scene,f*6,f)
                x,y=14+j*496,14+row*322
                image.paste(one.resize((480,270),Image.Resampling.LANCZOS),(x,y))
                art.say(d,(x+4,y+292),f'{idx:02}    {round(100*f)}%',23,art.PALE,400,'lm')
        image.save(out/('motion.jpg' if page==0 else f'motion-{page//6+1}.jpg'),quality=91,subsampling=0)


def verify(out,info):
    """Check original speech per shot and decode the final AAC track separately from effects."""
    fps=info['fps']
    length=info['frames']/fps
    timings=[]
    with wave.open(str(out/'narration.wav'),'rb') as f:
        rate=f.getframerate()
        for s in info['scenes']:
            tm=s['timing']
            first=round(tm['start_frame']*rate/fps)
            f.setpos(first)
            samples=array('h',f.readframes(round(tm['speech_end']*rate)-first))
            if sys.byteorder!='little':samples.byteswap()
            level=sum(x*x for x in samples)/max(1,len(samples))
            if tm['mode']=='silent' or level<64:
                raise RuntimeError(f"第 {s['number']} 镜未检出有效旁白")
            timings.append(dict(shot=s['number'],voice=tm['mode'],rms_dbfs=round(10*math.log10(level/32768**2),1)))
    movie=out/'film.mp4'
    streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(movie)]))['streams']
    v,a=streams[:2]
    if v['codec_name']!='h264' or a['codec_name']!='aac' or int(v['nb_frames'])!=info['frames']:
        raise RuntimeError('成片流或帧数校验失败')
    if abs(float(a['duration'])-length)>.035:
        raise RuntimeError('声画时长差距过大')
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(movie),
                                 '-map','0:v:0','-f','null',os.devnull,'-map','0:a:0',
                                 '-ac','1','-ar','8000','-f','s16le','pipe:1','-y'])
    if not any(raw):raise RuntimeError('成片音轨为空')
    return dict(version=VERSION,seconds=round(length,3),width=v['width'],height=v['height'],
                fps=fps,frames=info['frames'],shots=len(timings),
                diagrams=sum(s['kind']=='diagram' for s in info['scenes']),
                captions=sum(len(s['cues']) for s in info['scenes']),sound=timings,
                audio_seconds=float(a['duration']),sha256=cut.digest(movie))


def build(topic,data,out,mode='auto',height=1080,preview=False,voice=None,*,memory=None,review_mode='auto',cloud=None,media_root=None,own=False,hybrid=False,vision=False):
    """Create a new episode. Publish its directory atomically only after verification."""
    out=Path(out).resolve()
    if out.exists():raise FileExistsError(f'目录已存在，请另选输出名称以保留原版 {out}')
    memory=memory or growth.Session()
    if 'library' in data:data=memory.resolve(data)
    source=branding.resolve(data)
    data,decisions=pacing.prepare(source)
    report=None
    selector=None
    if vision:
        from vision_cut import Director
        selector=Director()
    if hybrid or media_root or any('material' in s for s in data['scenes']):
        data,report=mix.compose(data,media_root,own,selector=selector)
        mix.explain(report)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.youliao-') as scratch:
        folder=Path(scratch)/'episode'
        folder.mkdir()
        write_json(folder/'project.json',source)
        selected=folder/'project.json'
        if report and selector is None:
            mix.stage(data,media_root,folder)
        if decisions or report:
            selected=folder/'selected.json'
            write_json(selected,data)
        (folder/'topic.txt').write_text(topic+'\n',encoding='utf-8')
        review=editorial.check(data)
        notes,sources=editorial.report(data,review)
        write_json(folder/'audit.json',review)
        (folder/'编导手记.txt').write_text(notes+'\n',encoding='utf-8')
        (folder/'sources.txt').write_text('\n\n'.join(sources)+'\n',encoding='utf-8')
        (folder/'script.txt').write_text('\n\n'.join(s['text'] for s in data['scenes'])+'\n',encoding='utf-8')
        media=folder/'build'
        paced=bool(decisions and data['pacing']['mode']=='auto')
        if selector is not None:
            cloud=dict(cloud or {},selection=(selector,data,report))
        info=cut.run(selected,media,height=height,mode=mode,preview=preview,voice=voice,paced=paced,**(cloud or {}))
        appraisal=None
        if not preview:
            result=verify(media,info)
            if review_mode!='off':
                import review as reviewer
                info,result,appraisal=reviewer.process(
                    data,folder,info,result,verify,mode=review_mode)
        if report:
            import mix_view
            if selector is not None:
                import vision_view
                vision_view.write(folder,report,info,preview)
            stats=mix_view.write(folder,report,info,preview)
            if selector is not None:
                stats['vision']=dict(model=selector.model.name,assets=len(selector.inventory),
                                     choices=len(selector.decisions))
            if not preview:result['materials']=stats
        sheets(info,folder)
        selection=visual.report(data,folder,info)
        rhythm_stats=rhythm.report(data,folder,info,preview)
        if decisions:
            measures=pacing.report(folder,source,info,preview,decisions)
            if not preview:result['pacing']=measures
        if dubbing.enabled(data):
            recording=dubbing.report(folder,info,preview)
            if data['dubbing'].get('emotion'):
                import emotion
                recording['performance']=emotion.export(folder,info,preview)
                if cloud and cloud.get('listener'):
                    recording['listening']=cloud['listener'].publish(folder,info,preview)
                    if cloud.get('continuous'):
                        import continuous
                        recording['continuous']=continuous.publish(folder,info,preview)
            if not preview:result['dubbing']=recording
        memory.trace(data,info)
        if not preview:
            if appraisal:result['review']=appraisal
            result['editorial']=review
            if selection:result['visual']=selection
            if rhythm_stats:result['orchestration']=rhythm_stats
            write_json(folder/'check.json',result)
            print(f"音画技术检查通过。{result['diagrams']} 个图解镜头，{result['captions']} 条字幕，{result['seconds']} 秒。")
        if out.exists():raise FileExistsError(f'目标已存在 {out}')
        folder.rename(out)
    # Publish first. A failed render or even a failed rename must never grow the library.
    if memory.active:
        try:
            memory.finish(out,None if preview else result['sha256'])
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
            print('导出已保留。组件复核或本地画册未全部完成，请检查组件记录。',exc,file=sys.stderr)
    return out


def quick_plan(root):
    """Prefer the user's storyboard. Never hide a broken input by rendering the demo."""
    supplied = root / 'story.json'
    if supplied.exists() or supplied.is_symlink():
        if not supplied.is_file() or supplied.is_symlink():
            raise ValueError('请把普通文件 story.json 放在一键出片旁边。')
        return supplied
    modules={'story_api.py','story_clock.py','story_desk.py','story_desk.html'}
    if any(p.name.lower().startswith('story') and p.name not in modules and p.is_file() for p in root.iterdir()):
        raise ValueError('发现可能的分镜文件。请确认完整文件名为 story.json，留意多出的 .txt 或下载编号。')
    return root / 'examples' / 'candles.json'


def export_quick(path):
    """Keep a complete editable project and place a copy of its movie beside it."""
    movie = path / 'build' / 'film.mp4'
    target = path.with_suffix('.mp4')
    try:
        with movie.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst)
    except OSError as exc:
        print(f'成片已保存，无法另存快捷副本。{exc}', file=sys.stderr)
        return movie
    return target


def arguments(argv):
    if argv is None:argv=sys.argv[1:]
    p=argparse.ArgumentParser(prog='youliao',description='给一个选题，生成有画面、有解说、可重剪的中文视频。')
    p.add_argument('topic',nargs='?',help='用引号括起一句选题')
    p.add_argument('--version',action='version',version=VERSION)
    lib=p.add_mutually_exclusive_group()
    lib.add_argument('--library',action='store_true',help='列出本机积累的组件和同义名')
    lib.add_argument('--find',metavar='物件名',help='查询一件自绘组件和局部尺寸')
    lib.add_argument('--refresh-library',action='store_true',help='根据本机库里的文件重建离线画册')
    lib.add_argument('--no-library',action='store_true',help='本次不读取也不更新组件库，需自含图形')
    p.add_argument('--vision',action='store_true',help='启用已安装的本机中文图文模型，按配音选片段，需 --media')
    p.add_argument('--install-vision',action='store_true',help='单独下载并核验中文图文模型，约 191 MB')
    p.add_argument('--install-mood',action='store_true',help='单独安装本机语音情绪分类模型')
    p.add_argument('--listen',action='store_true',help='审听、局部修复与复检，含情绪导演')
    p.add_argument('--polish',action='store_true',help='整篇连读后在本机精修停顿，保留原声供对听。需指定 --mode doubao')
    p.add_argument('--continuous',action='store_true',help='豆包一次讲完整篇，按实际声音剪画面。审听保留整条原声，不能逐镜重配')
    p.add_argument('--mood',action='store_true',help='启用已安装的语音情绪模型，含 --listen')
    p.add_argument('--retakes',type=int,default=0,metavar='上限',help='只给有问题的镜头另配一版，默认 0，最高 4，豆包须先核价授权')
    p.add_argument('--emotion',action='store_true',help='启用情绪导演和逐镜复听，使用 --mode doubao 或 --mode local')
    batch=p.add_mutually_exclusive_group()
    batch.add_argument('--fresh-batch',metavar='编号',help='用新批次全部重新配音。整篇连读发一次，逐镜模式每镜一次')
    batch.add_argument('--resume-batch',metavar='编号',help='仅接续同一份稿件、表演与音色的指定批次')
    p.add_argument('--natural',action='store_true',help='更连贯的本机中文配音，保留旧模式供比较')
    p.add_argument('--media',type=Path,metavar='目录',help='只从此目录匹配已核权的素材，启用混合剪辑')
    p.add_argument('--own-media',action='store_true',help='声明指定目录内无说明的文件全部为本人拍摄且已确认可用，按文件名匹配')
    p.add_argument('--mix',action='store_true',help='生成选材记录和缺图任务，即使未指定素材目录')
    p.add_argument('--tasks',type=Path,help='配合 --check，将缺图任务另存为新 JSON 文件，无生成请求')
    p.add_argument('--ai',choices=['ollama','codex'],help='已配置的本机 Ollama 或明确选用的 Codex CLI')
    p.add_argument('--model',help='本地 Ollama 模型名')
    p.add_argument('--plan',type=Path,help='当前 AI 助手按 SKILL.md 写出的 JSON，- 表示标准输入')
    names=p.add_mutually_exclusive_group()
    names.add_argument('--channel',metavar='名字',help='本期在封面和正片上署名，最多 22 个字符')
    names.add_argument('--no-channel',action='store_const',dest='channel',const='',help='本期隐藏所有栏目署名')
    p.add_argument('--quick',action='store_true',help='一键出片。读取 --plan、当前目录的 story.json 或随包蜡烛示例，保存到 videos')
    p.add_argument('--legacy',action='store_true',help='仅为早期无编导记录的旧 --plan 工程启用兼容模式')
    p.add_argument('--check',action='store_true',help='仅检查 --plan 给出的图形、字幕及项目')
    p.add_argument('--dub',choices=['auto','off'],help='开启智能普通话配音或关闭以复现旧版')
    p.add_argument('--speaker',type=int,help='中文音色编号 3 到 102，默认按题材选择')
    p.add_argument('--style',choices=['auto',*dubbing.STYLES],help='朗读风格 story、explain、talk')
    p.add_argument('--pace',choices=pacing.MODES,help='导演节奏 auto 优化、report 只分析、off 关闭；旧稿默认关闭')
    p.add_argument('--no-accents',action='store_true',help='关闭新增拟音，保留原有手工音效')
    p.add_argument('--review',choices=['auto','report','off'],help='正式导出自动审片返修 auto，report 只检查，off 保留旧剪法')
    p.add_argument('--preview',action='store_true',help='输出插画、分镜、旁白及字幕，跳过视频编码')
    p.add_argument('--mode',choices=['auto','local','say','doubao'],default='auto',help='本机普通话、macOS 朗读或显式选择豆包语音 3.0')
    p.add_argument('--doubao-voice',choices=('wenrou','youyou'),help='豆包预置音色，默认温柔淑女，可选悠悠君子')
    p.add_argument('--approve-doubao',metavar='清单确认码',help='仅在已同意 --check 列出的发送范围与费用时使用')
    p.add_argument('--voice',help='macOS 系统音色，配合 --mode say')
    p.add_argument('--height',type=int,choices=(720,1080),default=1080)
    p.add_argument('-o','--output',type=Path,help='新建的单期文件夹，默认 episodes 下按时间命名')
    p.add_argument('--feedback',nargs='+',type=Path,metavar='路径',help='传入一个工程目录和一份或多份试看片反馈 JSON，单独运行')
    args=p.parse_args(argv)
    if args.install_mood:
        if len(argv)!=1:p.error('请单独执行 --install-mood')
        return args
    if not 0<=args.retakes<=4:p.error('每期重配上限为 0 至 4')
    if args.polish:args.continuous=True
    if args.continuous:
        if args.mode!='doubao':p.error('整篇连读需明确指定 --mode doubao')
        if args.retakes:p.error('整篇连读保留完整表演，不能逐镜重配，请去掉 --retakes')
        args.listen=True
    if args.retakes or args.mood:args.listen=True
    if args.listen:args.emotion=True
    if args.install_vision:
        if len(argv)!=1:p.error('请单独执行 --install-vision')
        return args
    if args.fresh_batch is not None or args.resume_batch is not None:
        if args.mode!='doubao':p.error('新配和续做批次只支持 --mode doubao')
        from doubao_directed import batch_name
        try:batch_name(args.fresh_batch if args.fresh_batch is not None else args.resume_batch)
        except ValueError as e:p.error(str(e))
        args.emotion=True
    if args.emotion and (args.dub=='off' or args.mode=='say' or args.voice or args.library or args.refresh_library or args.find is not None):
        p.error('情绪导演需要本机普通话或豆包语音 3.0')
    if args.vision and not args.media:p.error('--vision 需要 --media 指定一个已核对的目录')
    if args.natural and (args.dub=='off' or args.mode not in ('local','auto') or args.voice):
        p.error('--natural 只用于本机智能配音')
    if args.own_media and not args.media:
        p.error('--own-media 需要 --media，并确认无说明文件均由本人拍摄')
    if args.tasks and (not args.check or args.tasks.suffix.lower()!='.json'):
        p.error('--tasks 只用于 --check，请指定新的 JSON 文件')
    if args.mode!='doubao' and (args.doubao_voice or args.approve_doubao is not None):
        p.error('豆包选项只适用于 --mode doubao')
    if args.mode=='doubao':
        if args.voice is not None or args.speaker is not None or args.dub=='off':
            p.error('豆包配音不能与 --voice、--speaker 或 --dub off 同用')
        if args.check and args.approve_doubao is not None:
            p.error('检查阶段不会发送请求，无需确认码')
        if args.library or args.find is not None or args.refresh_library or args.feedback:
            p.error('请单独执行豆包配音')
    if args.feedback:
        if len(args.feedback)<2 or len(argv)!=len(args.feedback)+1 or argv[0]!='--feedback':
            p.error('请单独用 --feedback 工程文件夹 反馈.json，可加多份反馈文件')
        return args
    if args.review and (args.library or args.find is not None or args.refresh_library or args.preview or args.check):
        p.error('--review 只用于正式导出')
    if args.library or args.find is not None or args.refresh_library:
        if any([args.topic,args.quick,args.plan,args.check,args.preview,args.output,args.legacy,
                args.ai,args.model,args.voice,args.natural,args.mix,args.media,args.channel is not None,args.pace,args.no_accents,args.dub,args.speaker is not None,args.style]):
            p.error('请将查看组件库和制作视频分开执行')
        return args
    if args.quick:
        if args.ai or args.output or args.check or args.preview or args.model or args.voice or args.mode=='say':
            p.error('--quick 只用于已有分镜的本地出片，请勿另选编导、预览或输出目录')
        if args.topic and not args.plan:
            p.error('有新选题时请让助手先写分镜，再用 --quick --plan 指定文件')
        if args.mode!='doubao':args.mode='local'
    elif args.model is None:
        args.model=os.getenv('YOULIAO_MODEL')
    if args.legacy and not args.plan:p.error('--legacy 必须明确指定旧 --plan')
    if args.check and not args.plan:p.error('--check 仅检查已有计划，请提供 --plan')
    if args.plan and args.ai:p.error('--plan 与 --ai 二选一')
    if not args.topic and not (args.check or args.quick):p.error('请给一句选题。用法见 README.md')
    if args.topic and (not args.topic.strip() or len(args.topic)>1200):p.error('请提供 1 到 1200 字的选题')
    return args


def main(argv=None):
    args=arguments(sys.argv[1:] if argv is None else argv)
    # Keep the TTS credential out of all subprocesses (including local AI, FFmpeg).
    secret=os.environ.pop('DOUBAO_TTS_API_KEY',None)
    try:
        return _run(args,secret if args.mode=='doubao' else None)
    finally:
        if secret is not None:os.environ['DOUBAO_TTS_API_KEY']=secret


def _run(args,secret):
    if args.install_mood:
        import mood_model
        try:
            mood_model.install()
            return 0
        except (ValueError,RuntimeError,OSError,KeyboardInterrupt) as exc:
            print('情绪模型安装未完成。',exc,file=sys.stderr)
            return 1
    if args.install_vision:
        import vision_model
        return vision_model.main(['--install'])
    if args.feedback:
        import audience
        try:
            print(audience.summary(args.feedback[0],args.feedback[1:]))
            return 0
        except (OSError,ValueError,TypeError,IndexError,KeyError,AttributeError,OverflowError,RecursionError) as exc:
            print('无法汇总反馈。'+str(exc),file=sys.stderr)
            return 1
    try:
        if args.library or args.find is not None or args.refresh_library:
            growth.catalog(args.find,args.refresh_library)
            return 0
        memory=growth.Session(enabled=not args.no_library)
        if args.quick:
            if args.media and not args.plan and not Path('story.json').is_file():
                raise ValueError('混合出片需要 story.json 或 --plan 指定分镜。')
            if args.mode=='doubao' and not args.plan and not Path('story.json').is_file():
                raise ValueError('豆包出片需要 story.json 或 --plan 指定的分镜，不会发送示例。')
            args.plan=args.plan or quick_plan(Path.cwd())
            print('这次使用的分镜文件为', args.plan, flush=True)
            args.output=Path('videos')/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        if args.output and args.output.exists():raise FileExistsError('请另选新的输出目录。不会覆盖已有文件。')
        if args.plan:
            if str(args.plan)=='-':raw=sys.stdin.buffer.read(director.MAX_BYTES+1).decode('utf-8')
            else:
                if args.plan.stat().st_size>director.MAX_BYTES:raise ValueError('分镜文件超过 2 MB')
                raw=args.plan.read_text(encoding='utf-8-sig')
            data=director.unpack(raw,legacy=args.legacy,memory=memory)
            if args.quick:
                args.topic=args.topic or data.get('editorial',{}).get('topic') or data['title']
                print(f"正在制作《{data['title']}》，请等到出现“成片已保存”再关闭窗口。",flush=True)
        else:
            engine=args.ai or os.getenv('YOULIAO_AI') or ('ollama' if args.model else '')
            if not engine:
                raise ValueError('尚未选择编导。把这个文件夹和选题交给 AI 助手读 SKILL.md，或加 --model 已安装的本地模型名，或明确选择 --ai codex。')
            data=director.direct(args.topic,engine,args.model,memory=memory)
        if args.dub=='off' and (args.speaker is not None or args.style):
            raise ValueError('关闭智能配音后不需要指定新音色或语气')
        if not isinstance(data.get('dubbing',{}),dict):
            raise ValueError('请核对 dubbing 配音设置')
        cloud=None
        dub_mode=args.dub
        if args.mode=='doubao':
            if data.get('dubbing',{}).get('mode')=='off' and args.dub!='auto':
                raise ValueError('分镜已关闭智能配音，请明确加 --dub auto 或保留原方案。')
            dub_mode='auto'
            cloud=dict(doubao_voice=args.doubao_voice or 'wenrou',
                       doubao_approval=args.approve_doubao,credential=secret)
        if args.speaker is not None or args.style or (not args.plan and 'dubbing' not in data):
            dub_mode=dub_mode or 'auto'
        if args.emotion:
            data=dict(data,dubbing=dict(data.get('dubbing',{}),emotion=True))
        directed=data.get('dubbing',{}).get('emotion')
        if directed and cloud:
            cloud.update(fresh_batch=args.fresh_batch,resume_batch=args.resume_batch)
            if args.continuous:cloud['continuous']=True
            if args.polish:
                cloud['polish']=True
                print('智能停连已开启。整篇合成后在本机核对字时和波形，只剪安全的低电平片段。保留原声，不增加请求。')
        extra={'natural':True} if args.natural or (directed and args.mode in ('auto','local')) else {}
        data=dubbing.configure(data,dub_mode,args.speaker,args.style,**extra)
        if dubbing.enabled(data) and (args.mode=='say' or args.voice):
            raise ValueError('使用系统朗读时请加 --dub off')
        if args.no_accents and not args.pace and 'pacing' not in data:
            raise ValueError('新拟音只在导演节奏中启用，旧稿无需 --no-accents')
        data=pacing.configure(data,args.pace,args.no_accents)
        if memory.active:memory.summary()
        if args.channel is not None or args.check:
            data=branding.resolve(data,args.channel)
        print(editorial.summary(editorial.check(data, required=not args.legacy)),flush=True)
        listener=None
        if args.listen:
            from listening import Listener
            listener=Listener(args.retakes,args.mood)
        if args.check:
            data,decisions=pacing.prepare(data)
            if decisions:
                for d in decisions:
                    if d['candidate']:
                        state='采用短稿' if d['used'] else '保留原稿'
                        print(f"第 {d['shot']} 镜    {state}    {d['trim_reason']}")
            if args.mix or args.media or args.tasks or any('material' in s for s in data['scenes']):
                selector=None
                if args.vision:
                    from vision_cut import Director
                    selector=Director()
                data,report=mix.compose(data,args.media,args.own_media,selector=selector)
                if args.tasks:
                    with args.tasks.open('x',encoding='utf-8') as file:
                        json.dump(dict(tasks=report['tasks']),file,ensure_ascii=False,indent=2)
                mix.explain(report)
            dub=dubbing.compile_plan(data)
            if cloud:
                if args.continuous:
                    import story_api
                    story_api.quote(data['scenes'],dub,cloud['doubao_voice'],args.fresh_batch,args.resume_batch)
                elif dub and dub.get('emotion'):
                    import doubao_directed
                    doubao_directed.quote(data['scenes'],dub,cloud['doubao_voice'],args.fresh_batch,args.resume_batch,args.retakes)
                else:
                    import doubao
                    doubao.quote(data['scenes'],cloud['doubao_voice'])
            elif dub:
                from mandarin import Frontend
                from voice_model import MODEL
                reader=Frontend(MODEL) if (MODEL/'tokens.txt').is_file() else None
                for i,item in enumerate(dub['items'],1):
                    if item.get('direction'):
                        d=item['direction']
                        print(f"本机表演计划 {i:02}  {d['emotion']}  {d['speed']:.2f}  {d['instruction']}")
                    for note in item['warnings']:print('复听提示',i,note)
                    if reader:
                        for part in item['groups']:reader.encode(part['text'],dub['readings'])
                if not reader:print('未安装词典，仅检查配音字段')
                print('配音设计',dubbing.STYLES[dub['style']],'中文音色',dub['sid'])
            _,rows=visual.design(data)
            for row in rows:
                if data['scenes'][row['shot']-1].get('_media'):continue
                note='    配音后核对跟随 '+'、'.join(row['follow_candidates']) if row.get('follow_candidates') else ''
                print(f"{row['shot']:02}  {row['pick']}  {row['transition']['type']}  {row['reason']}{note}")
            print('分镜数据、绘图指令及字幕文本通过静态检查。')
            return 0
        out=args.output or Path('episodes')/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        try:
            # The saved plan remembers the selected export policy on another computer.
            policy=args.review or data.get('auto_review','auto')
            if policy not in ('auto','report','off'):raise ValueError('auto_review 只能填 auto、report、off')
            if args.review:data=dict(data,auto_review=policy)
            if listener:
                cloud=dict(cloud or {},listener=listener)
            path=build(args.topic,data,out,args.mode,args.height,args.preview,args.voice,memory=memory,review_mode=policy,cloud=cloud,media_root=args.media,own=args.own_media,hybrid=args.mix,vision=args.vision)
        except Exception:
            if not args.plan or str(args.plan)=='-':
                with tempfile.NamedTemporaryFile('w',dir='.',prefix='draft-',suffix='.json',encoding='utf-8',delete=False) as f:
                    json.dump(data,f,ensure_ascii=False,indent=2)
                    print('已保留编导结果，可用 --plan 重新渲染',f.name,file=sys.stderr)
            raise
        if args.quick:
            print('成片已保存。打开 videos 文件夹，双击最新的 MP4。',export_quick(path))
        else:
            print('分镜' if args.preview else '成片',path/'build'/('storyboard.jpg' if args.preview else 'film.mp4'))
        return 0
    except (EOFError,KeyboardInterrupt):
        print('操作已中止。如已提交，请先核对用量和缓存。',file=sys.stderr)
        return 1
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RuntimeError,OSError,subprocess.SubprocessError,wave.Error) as exc:
        print('未出片。'+str(exc),file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
