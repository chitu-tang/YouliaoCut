"""Standalone one-request connectivity check. No secret is persistently stored."""
from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
import sys
import warnings
from decimal import Decimal

import doubao_api as api

LINE = '小鱼一眨眼。月亮怎么碎了？'
ROOT = Path(__file__).resolve().parent
VOICES = {'wenrou': ('温柔淑女 3.0', api._VOICES[0]),
          'youyou': ('悠悠君子 3.0', api._VOICES[1])}


def units(line):
    return sum(2 if '\u3400' <= ch <= '\u9fff' or '\U00020000' <= ch <= '\U000323af' else 1 for ch in line)


def price(n):
    return f'{Decimal(n)*Decimal("0.00015"):.5f}'.rstrip('0').rstrip('.') or '0'


def read_key():
    key = os.environ.get('DOUBAO_TTS_API_KEY','').strip()
    if not key:
        if not sys.stdin.isatty():
            raise ValueError('请在本机终端输入豆包语音 API Key，或配置 DOUBAO_TTS_API_KEY。不要发给助手。')
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            try:
                key=getpass.getpass('请粘贴豆包语音 API Key。屏幕不显示字符，按回车提交。留空退出。\n').strip()
            except getpass.GetPassWarning:
                raise ValueError('当前终端不能隐藏输入，请改在系统终端运行。') from None
    if not key:
        raise ValueError('输入为空，没有发送请求。')
    api.validate_key(key)
    return key


def probe(folder, check=False):
    name, voice = VOICES['wenrou']
    n=units(LINE)
    print('豆包语音 3.0 · 单次 API 验证 / '+name)
    print('只提交这句测试文字和必要的合成参数、鉴权信息到火山引擎 voice.cn-beijing.volces.com')
    print('「'+LINE+'」')
    print(f'仅 1 次，约 {n} 个计费字符。按 1.5 元/万字符估算 {price(n)} 元。以实际账单为准。')
    print('确认接受发送和可能的费用再输入密钥。密钥不会保存。')
    if check:
        print('仅检查设置，没有联网。')
        return 0
    folder=Path(folder)
    mp3=folder/'试音.mp3'
    pending=folder/'请求待核对.txt'
    status=folder/'验证结果.txt'
    if mp3.exists():
        print('已有样音，未重复请求。',mp3)
        return 0
    if pending.exists():
        raise ValueError('上次请求状态待核对，请先看验证结果和控制台用量。未重发。')
    if not sys.stdin.isatty() or os.getenv('DOUBAO_TTS_API_KEY','').strip():
        if not sys.stdin.isatty() or input('使用已配置的密钥，输入 YES 同意发送并接受费用。\n').strip()!='YES':
            raise ValueError('尚未在终端确认，未发送。')
    key=read_key()
    folder.mkdir(parents=True,exist_ok=True)
    with pending.open('x',encoding='utf-8') as f:
        f.write('仅一次连通验证，未自动重试。')
    print('已收到非空输入。正在连接火山引擎…',flush=True)
    try:
        data,words=api.synthesize(LINE,voice,key)
    except api.SeedError as e:
        status.write_text('未通过\n'+str(e)+'\n没有自动重试。',encoding='utf-8')
        raise
    finally:
        del key
    with mp3.open('xb') as f:
        f.write(data)
    (folder/'时间戳.json').write_text(json.dumps(words,ensure_ascii=False,indent=2),encoding='utf-8')
    msg=f'API 请求成功。已收到 {len(data)} 字节 MP3 和 {len(words)} 组字幕。'
    status.write_text(msg,encoding='utf-8')
    pending.unlink()
    print(msg,mp3)
    return 0


if __name__=='__main__':
    try:
        if sys.argv[1:] not in ([],['--check']):
            raise ValueError('请勿通过命令行传入密钥。仅支持 --check。')
        sys.exit(probe(ROOT/'豆包验证结果',bool(sys.argv[1:])))
    except (EOFError,KeyboardInterrupt):
        sys.exit('已取消，若已发送请先核对用量。')
    except (api.SeedError,ValueError,OSError) as e:
        sys.exit('已暂停。'+str(e))
