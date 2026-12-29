"""Install and run the local Mandarin voice. No network during narration."""
from __future__ import annotations

import argparse
from array import array
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave

DIRECTORY = Path(__file__).resolve().parent / ".runtime" / "voice"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/6992629d6fdfcf57cbf19cae34e747a532a390f6/zh/zh_CN/huayan/medium/"
MODEL = "zh_CN-huayan-medium.onnx"
FILES = {
    MODEL: (63201294, "9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d"),
    MODEL + ".json": (4822, "d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b"),
}


def _valid(path):
    size, sha = FILES[path.name]
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for buffer in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(buffer)
    return digest.hexdigest() == sha


def verified_model():
    for name in FILES:
        path = DIRECTORY / name
        if not _valid(path):
            raise RuntimeError(f"缺少或无法验证 {name}，请重新运行安装程序或 python tts_local.py --install")
    return DIRECTORY / MODEL


def _download(name):
    target = DIRECTORY / name
    if _valid(target):
        return
    print(f"从 Hugging Face 下载 {name}，约 {FILES[name][0]/1e6:g} MB", flush=True)
    with tempfile.TemporaryDirectory(dir=DIRECTORY) as tmp:
        work = Path(tmp) / name
        for attempt, suffix in enumerate(("", "?download=true", "")):
            try:
                req = urllib.request.Request(BASE + name + suffix, headers={"User-Agent": "YouliaoCut/0.6"})
                with urllib.request.urlopen(req, timeout=45) as src, work.open("wb") as out:
                    if not src.geturl().startswith("https://"):
                        raise RuntimeError("下载须使用 HTTPS")
                    for block in iter(lambda: src.read(512 * 1024), b""):
                        if out.tell() + len(block) > FILES[name][0]:
                            raise RuntimeError(f"{name} 超出预期大小，拒绝安装")
                        out.write(block)
                if not _valid(work):
                    raise OSError("文件大小或 SHA-256 校验未通过")
                work.replace(target)
                return
            except (OSError, HTTPException) as exc:
                if attempt == 2:
                    raise RuntimeError(f"{name} 下载失败，检查网络或按 VOICE.md 手动准备。{exc}") from exc
                print("未能完成下载，将重试", flush=True)
                time.sleep(1 + attempt)


def install():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        _download(name)


def check_wav(target):
    try:
        with wave.open(str(target), "rb") as wav:
            if wav.getsampwidth() != 2 or wav.getnchannels() != 1 or wav.getframerate() != 22050:
                raise RuntimeError("普通话引擎输出异常，预期单声道 22050 Hz PCM16")
            sound = array("h", wav.readframes(wav.getnframes()))
    except (OSError, EOFError, wave.Error) as exc:
        raise RuntimeError(f"普通话引擎未生成可用 WAV。{exc}") from exc
    if sys.byteorder != "little":
        sound.byteswap()
    if len(sound) < 1102 or max(map(abs, sound)) < 64:
        raise RuntimeError("普通话引擎未产生有效人声，请检查文字和音色")


def narrate(text, target, model=None):
    """Render one clip via a separate Piper command, sending text on stdin only."""
    if model is None:
        model = verified_model()
    line = " ".join(text.split()).replace("[[", "［［").replace("]]", "］］")
    if not line:
        raise RuntimeError("旁白为空")
    command = [
        sys.executable, "-I", "-X", "utf8", "-m", "piper_tts", "-m", str(model),
        "-f", str(Path(target).resolve()), "--length-scale", "1.18",
        "--noise-scale", "0.0", "--noise-w-scale", "0.0", "--sentence-silence", "0.13",
    ]
    try:
        result = subprocess.run(
            command, input=(line + "\n").encode("utf-8"), stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, timeout=180,
            env={**os.environ, "ORT_DISABLE_TELEMETRY": "1"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"本机普通话合成失败。{exc}") from exc
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip().splitlines()
        hint = message[-1][:300] if message else str(result.returncode)
        raise RuntimeError(f"Piper 运行失败，请检查安装环境。{hint}")
    check_wav(target)
    return target


def main():
    parser = argparse.ArgumentParser(description="准备或离线检查普通话音色")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--install", action="store_true", help="下载并校验公开音色")
    modes.add_argument("--check", action="store_true", help="离线试音")
    args = parser.parse_args()
    try:
        if args.install:
            install()
        with tempfile.TemporaryDirectory() as tmp:
            narrate("听得到吗？普通话配音已经准备好了。", Path(tmp) / "sample.wav")
        print("离线普通话试音通过，Piper / zh_CN-huayan-medium")
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"无法准备配音。{exc}\n")


if __name__ == "__main__":
    main()
