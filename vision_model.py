"""CPU-only Chinese-CLIP. Only --install fetches files. Never send project data."""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata

import numpy as np
from PIL import Image

REPO = 'Xenova/chinese-clip-vit-base-patch16'
REVISION = 'f26904860903e70e050b8f48255e5f48401816e9'
BASE = f'https://huggingface.co/{REPO}/resolve/{REVISION}/'
DIRECTORY = Path(__file__).resolve().parent / '.runtime' / 'vision'
MODEL = 'model_quantized.onnx'
FILES = {
    MODEL: ('onnx/'+MODEL, 190842404, 'a2c2849329eafb24100acec5a9421a39f8cb445296444c5c98855b69e5e7a751'),
    'vocab.txt': ('vocab.txt', 109540, '45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c'),
}
MEAN = np.array([.48145466,.4578275,.40821073], dtype=np.float32)
STD = np.array([.26862954,.26130258,.27577711], dtype=np.float32)


def _valid(path):
    _,size,sha = FILES[path.name]
    if (path.is_symlink() or not path.is_file() or path.stat().st_size != size):
        return False
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(1<<20),b''):
            digest.update(buf)
    return digest.hexdigest() == sha


def installed():
    return all(_valid(DIRECTORY/name) for name in FILES)


def install():
    if DIRECTORY.is_symlink() or DIRECTORY.parent.is_symlink():
        raise RuntimeError('请将模型安装在包内普通目录')
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    for name,(remote,size,_) in FILES.items():
        target = DIRECTORY/name
        if _valid(target):
            continue
        print(f'从 Hugging Face 下载 {name}，约 {size/1e6:.1f} MB', flush=True)
        with tempfile.TemporaryDirectory(dir=DIRECTORY) as tmp:
            work = Path(tmp)/name
            cmd = ['curl.exe' if os.name=='nt' else 'curl', '-q', '--proto', '=https',
                   '--proto-redir', '=https', '-fsSL', '--retry','2','--connect-timeout','25',
                   '--max-time','600','--max-filesize',str(size),'-o',str(work),BASE+remote]
            # curl gets a fixed public URL, never a plan, token or local asset.
            env={k:v for k,v in os.environ.items() if k.upper() in {
                'SYSTEMROOT','WINDIR','PATH','TMP','TEMP','TMPDIR','HTTPS_PROXY','NO_PROXY',
                'CURL_CA_BUNDLE','SSL_CERT_FILE','SSL_CERT_DIR'}}
            subprocess.run(cmd,check=True,env=env)
            if not _valid(work):
                raise RuntimeError(f'{name} 未通过 SHA-256 校验，请重试安装')
            work.replace(target)


def _basic(text):
    """BERT Chinese basic tokenization. Split CJK characters before WordPiece."""
    token=[]
    for c in unicodedata.normalize('NFD',text.lower()):
        n=ord(c)
        category=unicodedata.category(c)
        space=c in ' \r\n\t' or category=='Zs'
        if not space and (category in ('Cc','Cf','Mn') or c=='\ufffd'):
            continue
        ideograph=(0x4E00<=n<=0x9FFF or 0x3400<=n<=0x4DBF or 0xF900<=n<=0xFAFF or
                    0x20000<=n<=0x2A6DF or 0x2A700<=n<=0x2B73F or 0x2B740<=n<=0x2B81F or
                    0x2B820<=n<=0x2CEAF or 0x2F800<=n<=0x2FA1F)
        punct=category.startswith('P') or 33<=n<=47 or 58<=n<=64 or 91<=n<=96 or 123<=n<=126
        if space or ideograph or punct:
            if token:
                yield ''.join(token)
                token.clear()
            if not space:
                yield c
        else:
            token.append(c)
    if token:
        yield ''.join(token)


def _pieces(token,vocab):
    if len(token)>100:
        return [100]
    ids=[]
    start=0
    while start<len(token):
        for end in range(len(token),start,-1):
            word=('##' if start else '')+token[start:end]
            if word in vocab:
                ids.append(vocab[word])
                start=end
                break
        else:
            return [100]
    return ids


def _tokens(text,vocab):
    if not isinstance(text,str) or not text.strip() or len(text)>2048:
        raise ValueError('画面描述须是 1 到 2048 字的文字')
    result=[]
    for t in _basic(text):
        result.extend(_pieces(t,vocab))
        if len(result)>=50:
            break
    if not result:
        raise ValueError('画面描述不含可读字符')
    return [101,*result[:50],102]


def _pixels(im):
    # Chinese-CLIP uses a full-frame bicubic resize, not a central square crop.
    image=im.convert('RGB').resize((224,224),Image.Resampling.BICUBIC)
    data=np.asarray(image,dtype=np.float32)/255
    return ((data-MEAN)/STD).transpose(2,0,1)


@lru_cache(maxsize=1)
def _load(directory):
    if not installed():
        raise RuntimeError('缺少或无法验证中文图文模型，请先运行 vision_model.py --install')
    import onnxruntime as rt
    if hasattr(rt, "disable_telemetry_events"):
        rt.disable_telemetry_events()
    options=rt.SessionOptions()
    options.intra_op_num_threads=min(4,os.cpu_count() or 1)
    options.inter_op_num_threads=1
    options.add_session_config_entry('session.intra_op.allow_spinning','0')
    try:
        session=rt.InferenceSession(str(directory/MODEL), options, providers=['CPUExecutionProvider'])
    except Exception as exc:
        raise RuntimeError('无法加载中文图文模型，请检查本地 ONNX Runtime 安装和内存') from exc
    # splitlines() would incorrectly split the U+2028 tokens and shift the IDs.
    with (directory/'vocab.txt').open(encoding='utf-8') as f:
        vocab={word.rstrip('\n'):i for i,word in enumerate(f)}
    return session,vocab


class Vision:
    """Normalized, row-aligned vectors. Keep dynamic quantization independent of neighbors."""
    name='Chinese-CLIP ViT-B/16 · ONNX INT8'
    revision=REVISION

    def __init__(self):
        self._session,self._vocab=_load(DIRECTORY)

    def _run(self,output,ids,pixels):
        ids=np.array([ids],dtype=np.int64)
        inputs=dict(input_ids=ids,attention_mask=np.ones_like(ids),pixel_values=pixels[None,...])
        try:
            vector=self._session.run([output],inputs)[0][0]
        except Exception as exc:
            raise RuntimeError('本机中文图文匹配失败，请检查运行环境') from exc
        norm=np.linalg.norm(vector)
        if vector.shape!=(512,) or not np.isfinite(norm) or norm<1e-8:
            raise RuntimeError('图文向量异常，已停止本次分析')
        return vector/norm

    def images(self,images):
        rows=np.empty((len(images),512),dtype=np.float32)
        for i,image in enumerate(images):
            rows[i]=self._run('image_embeds',[101,102],_pixels(image))
        return rows

    def texts(self,texts):
        rows=np.empty((len(texts),512),dtype=np.float32)
        blank=np.zeros((3,224,224),dtype=np.float32)
        for i,text in enumerate(texts):
            rows[i]=self._run('text_embeds',_tokens(text,self._vocab),blank)
        return rows


def main(argv=None):
    p=argparse.ArgumentParser(description='中文图文匹配模型。本机检验，只有 --install 可联网下载。')
    p.add_argument('--install',action='store_true',help='从 Hugging Face 下载约 191 MB 模型及词表')
    args=p.parse_args(argv)
    try:
        if args.install:
            install()
        model=Vision()
        with Image.open(Path(__file__).resolve().parent/'examples/moon-media/fullmoon.jpg') as image:
            score=model.images([image])@model.texts(['月亮','橘猫']).T
        if score[0,0]<=score[0,1]:
            raise RuntimeError('本机测试未能区分满月与橘猫，请核对安装')
        print(f'{model.name} 通过本机图文测试。满月照片与“月亮”的相似度 {score[0,0]:.3f}，与“橘猫” {score[0,1]:.3f}')
        return 0
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,ImportError) as exc:
        print('未能启用中文图文匹配。'+str(exc), file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
