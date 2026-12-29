"""Local Mandarin synthesis assets. Only the installer calls the network."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time

import numpy as np

ROOT=Path(__file__).resolve().parent/'.runtime'
NAME='kokoro-int8-multi-lang-v1_1'
URL='https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/'+NAME+'.tar.bz2'
ARCHIVE_SIZE=147082503
ARCHIVE_SHA='6ea79a9e7384721688b715d0fd4075a057559ca98e82b17760ead993918c777c'
RATE=24000
MODEL=ROOT/NAME
FILES={'LICENSE': 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30',
 'README.md': 'e2d39356ea4d67ac15c39a7e5a238ea12b0f6fb8a55bb0c87bc2f659eb1cf7ac',
 'lexicon-us-en.txt': '7daaab53a181be9885b853a8582bf1838186317e5dadacbcef9c426d6fa0da14',
 'lexicon-zh.txt': 'b8a5355d282c26b2e6b739c79dcf9a899f92abd7af3361f4039684b384da9486',
 'model.int8.onnx': '6fecfd4acbca77f759df4236dfd67b029942147cc04c033999e794d950cad467',
 'tokens.txt': '931ab2df2400cd65d580a22402024c2347ced8ae9ea300e545144b1aacc48e14',
 'voices.bin': 'e64a5a581d8c2a350d848f51c3121657cd83aa07ed6109172177345874a7244c'}


def fingerprint(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()


def checked(directory=MODEL):
    if any(not (directory/name).is_file() or fingerprint(directory/name)!=digest
           for name,digest in FILES.items()):
        raise RuntimeError('新普通话模型不完整或校验失败。请重新运行安装程序。可用 --dub off 复现旧配音。')
    return directory


def extract(archive,target):
    # Never use archive paths as destinations. Only copy regular, pinned files.
    if archive.stat().st_size!=ARCHIVE_SIZE or fingerprint(archive)!=ARCHIVE_SHA:
        raise RuntimeError('普通话模型压缩包大小或校验值不符')
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp=Path(work)
        with tarfile.open(archive,mode='r|bz2') as tar:
            for item in tar:
                name=item.name.removeprefix(NAME+'/')
                if item.name!=NAME+'/'+name or name not in FILES:continue
                if not item.isfile() or not 0<item.size<=180_000_000:
                    raise RuntimeError('语音模型目录结构无效')
                dst=tmp/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                with tar.extractfile(item) as src,dst.open('xb') as out:
                    shutil.copyfileobj(src,out)
        checked(tmp)
        target.mkdir(parents=True,exist_ok=True)
        for name in FILES:
            (target/name).parent.mkdir(exist_ok=True,parents=True)
            (tmp/name).replace(target/name)


def install():
    try:
        checked()
        return
    except RuntimeError:
        pass
    ROOT.mkdir(parents=True,exist_ok=True)
    part=ROOT/(NAME+'.tar.bz2.part')
    print('下载 Kokoro 普通话音色，约 147 MB。意外中断可再次运行安装。',flush=True)
    for attempt in range(3):
        if part.is_file() and part.stat().st_size>=ARCHIVE_SIZE:
            if part.stat().st_size==ARCHIVE_SIZE and fingerprint(part)==ARCHIVE_SHA:break
            part.unlink()
        cmd=['curl.exe' if os.name=='nt' else 'curl','-q','--proto','=https',
             '--proto-redir','=https','-fLsS','--connect-timeout','30','--max-time','600',
             '--max-filesize',str(ARCHIVE_SIZE),'-C','-','-o',str(part),URL]
        status=subprocess.run(cmd,check=False).returncode
        if (status==0 and part.is_file() and part.stat().st_size==ARCHIVE_SIZE
                and fingerprint(part)==ARCHIVE_SHA):break
        if status in (33,36,63) and part.is_file():part.unlink()
        if attempt<2:
            print('暂未下载完整，正在重试…',flush=True)
            time.sleep(attempt+1)
    else:
        raise RuntimeError('无法下载或校验普通话模型，见 VOICE.md 离线安装方法')
    extract(part,MODEL)
    part.unlink()
    checked()


class Engine:
    """Use the model's token durations, including both boundary tokens."""
    def __init__(self):
        os.environ['ORT_DISABLE_TELEMETRY']='1'
        import onnxruntime as ort
        import mandarin
        directory=checked()
        ort.disable_telemetry_events()
        opt=ort.SessionOptions()
        opt.inter_op_num_threads=1
        opt.intra_op_num_threads=min(4,os.cpu_count() or 1)
        opt.log_severity_level=3
        self.frontend=mandarin.Frontend(directory)
        self.bank=np.memmap(directory/'voices.bin',dtype='<f4',mode='r').reshape(103,510,256)
        self.net=ort.InferenceSession(str(directory/'model.int8.onnx'),sess_options=opt,
                                      providers=['CPUExecutionProvider'])
        self.names=dict(x.split('->') for x in self.net.get_modelmeta().custom_metadata_map['id2speaker'].split(','))

    def take(self,text,sid,speed,readings,*,natural=False):
        if type(sid)!=int or not 3<=sid<=102 or not .6<=speed<=1.7:
            raise ValueError('请检查中文音色编号和语速')
        options={'natural':True} if natural else {}
        ids,offsets=self.frontend.encode(text,readings,**options)
        n=len(ids)
        if not 1<=n<=510 or len(offsets)!=n:
            raise ValueError('单句太长或未找到可读内容，请按意思拆句')
        try:
            pcm,ticks=self.net.run(None,dict(tokens=np.array([[0,*ids,0]],dtype=np.int64),
                                             style=self.bank[sid,n-1:n],speed=np.array([speed],dtype=np.float32)))
        except Exception as exc:
            raise RuntimeError('本地普通话合成失败，请检查该镜分句和读法') from exc
        if (len(ticks)!=n+2 or np.any(ticks<=0) or ticks.sum()*600!=len(pcm)
                or not np.all(np.isfinite(pcm)) or len(pcm)<1200 or len(pcm)>RATE*90):
            raise RuntimeError('没有取得可信的语音与发音时长')
        edges=np.cumsum(ticks,dtype=np.int64)*600
        # Multiple phones per character. Keep the actual start of the first one.
        starts={}
        for k,a in zip(offsets,edges):starts.setdefault(int(k),int(a))
        return pcm,starts


def main():
    parser=argparse.ArgumentParser(description='Kokoro 普通话安装及离线试音')
    parser.add_argument('--check',action='store_true',help='只做离线试音')
    args=parser.parse_args()
    if not args.check:install()
    engine=Engine()
    pcm,marks=engine.take('可以开始了。',3,1.,{})
    if len(marks)<4 or np.max(abs(pcm))<.015:
        raise RuntimeError('音色试音失败，请重新安装')
    print('Kokoro 中文离线试音及发音计时通过。')


if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError,ImportError,tarfile.TarError) as error:
        raise SystemExit('新配音未就绪。'+str(error))
