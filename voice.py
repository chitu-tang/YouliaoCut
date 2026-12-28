"""本地旁白剪辑。每份音源只解码一次，按采样点剪切，镜头边界落在帧格上。"""
from __future__ import annotations

import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import warnings
import tts_local
import wave
from pathlib import Path

RATE = 24000
_HAN = re.compile(r"[\u3400-\u9fff]")
_FORMATS = "wav,mp3,flac,aiff,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,asf,mpegts,caf"


def _source(base, value):
    if not isinstance(value, (str, Path)) or re.match(r"^(?:[a-zA-Z][\w+.-]*:|[/\\]{2})", str(value)):
        raise ValueError("音源须为项目内的本地文件")
    path = (base / value).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError(f"找不到项目内的音源，或路径越界 {value}")
    return path


def _seconds(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or (isinstance(value, float) and not math.isfinite(value)) or value < 0):
        raise ValueError(f"秒数必须是非负有限数，收到 {value!r}")
    return value


def _run(args):
    try:
        subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"未找到 {args[0]}") from exc
    except subprocess.CalledProcessError as exc:
        err = exc.stderr.decode(errors="replace").strip()[-500:]
        raise RuntimeError(f"{args[0]} 失败 {err}") from exc


def _decode(source, target):
    # 禁止网络协议和可引用外部文件的播放列表，只解码第一条音轨。
    _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
          "-protocol_whitelist", "file", "-format_whitelist", _FORMATS,
          "-i", str(source), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE),
          "-f", "s16le", str(target)])
    if not target.stat().st_size:
        raise ValueError(f"未解码出可用音频 {source.name}")
    return target


def _say(text, voice, tmp, index):
    if sys.platform != "darwin" or not shutil.which("say"):
        raise RuntimeError("系统朗读需要 macOS 的 say")
    src, dst = tmp / f"{index}.txt", tmp / f"{index}.aiff"
    src.write_text(text.replace("[[", "［［"), encoding="utf-8")
    chosen = voice or ("Tingting" if _HAN.search(text) else None)
    args = ["say"] + (["-v", chosen] if chosen else [])
    _run(args + ["-f", str(src), "-o", str(dst)])
    return dst


def _estimate(text):
    words = len(re.findall(r"[a-zA-Z0-9]+(?:['’-][a-zA-Z0-9]+)*", text))
    other = len(re.findall(r"[^\W_a-zA-Z0-9]", text))
    return max(1.0, words / 2.6 + other / 4.3 + 0.12 * len(re.findall(r"[。，！？,.!?]", text)))


def _clip(pcm, scene):
    count = pcm.stat().st_size // 2
    start = _seconds(scene.get("start", 0))
    end = _seconds(scene.get("end", count / RATE))
    if start >= end or end > count / RATE:
        raise ValueError(f"剪点 {start}–{end} 秒无效，音轨长 {count / RATE:.6f} 秒")
    a, b = round(start * RATE), round(end * RATE)
    if b <= a:
        raise ValueError("所选片段不足一个采样点")
    with pcm.open("rb") as f:
        f.seek(a * 2)
        data = bytearray(f.read((b - a) * 2))
    # 只在接缝两端做不超过 4 ms 的淡入淡出，不动中间音量和停顿。
    fade = min(RATE // 250, (b - a) // 4)
    for i in range(fade):
        for offset in (i * 2, len(data) - 2 - i * 2):
            value, = struct.unpack_from("<h", data, offset)
            struct.pack_into("<h", data, offset, round(value * i / fade))
    return data


def _zeros(writer, samples):
    while samples > 0:
        n = min(samples, RATE)
        writer.writeframesraw(bytes(2 * n))
        samples -= n


def prepare(scenes, base, out, fps, mode="auto", voice=None, track=None):
    """返回逐镜时间表及单声道 WAV。end_frame 不含，speech_end 以全片秒计。

    auto 优先取原声，缺省使用本地普通话。local、say 和 silent 分别强制本地合成、系统朗读和静音。
    track 必须逐段给出 start/end，独立 audio 缺省使用整段。
    """
    if not scenes or mode not in ("auto", "local", "say", "silent"):
        raise ValueError("请提供非空分镜和有效的声音模式 auto/local/say/silent")
    if not 1 <= _seconds(fps) <= RATE:
        raise ValueError("帧率超出范围")
    base, out = Path(base).resolve(), Path(out)
    shared = _source(base, track) if track is not None else None
    final = out / "narration.wav"
    frame, cursor = 0, 0
    timeline, cache = [], {}
    if voice and mode == "local":
        raise ValueError("--voice 只选择 macOS 系统音色，请改用 --mode say")
    engine = "say" if voice else "local"
    model = None
    with tempfile.TemporaryDirectory(dir=out.resolve()) as folder:
        tmp = Path(folder)
        draft = tmp / "narration.wav"
        with wave.open(str(draft), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for index, scene in enumerate(scenes, 1):
                text = scene.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"第 {index} 段缺少有效口播文字")
                text = text.strip()
                own = scene.get("audio")
                source = _source(base, own) if own is not None else shared
                if source == final.resolve():
                    raise ValueError("输出文件不能覆盖旁白音源")
                kind = mode
                if kind == "auto":
                    kind = "audio" if source else engine
                if kind == "audio" and own is None and not {"start", "end"} <= scene.keys():
                    raise ValueError(f"第 {index} 段使用共用音轨，必须指定 start 和 end")
                if mode == "auto" and not source and ("start" in scene or "end" in scene):
                    raise ValueError(f"第 {index} 段有剪点但缺少对应音源")
                if kind == "local":
                    try:
                        if model is None:
                            model = tts_local.verified_model()
                        source = tts_local.narrate(text, tmp / f"{index}.wav", model)
                    except RuntimeError as exc:
                        if mode != "auto" or sys.platform != "darwin" or model is not None and any(
                            row["mode"] == "local" for row in timeline
                        ):
                            raise RuntimeError(f"第 {index} 段本地合成失败。{exc}") from exc
                        warnings.warn(f"{exc}。将尝试 macOS 系统朗读。", RuntimeWarning)
                        engine = kind = "say"
                if kind == "say":
                    try:
                        source = _say(text, voice, tmp, index)
                        cache[source] = _decode(source, tmp / f"{index}.pcm")
                    except (RuntimeError, ValueError) as exc:
                        raise RuntimeError(
                            f"第 {index} 段系统朗读失败，请检查系统音色或安装本地语音。"
                            f"需要无声预览时使用 --mode silent。{exc}"
                        ) from exc
                if kind != "silent":
                    if source not in cache:
                        cache[source] = _decode(source, tmp / f"{index}.pcm")
                    try:
                        data = _clip(cache[source], scene if kind == "audio" else {})
                    except ValueError as exc:
                        raise ValueError(f"第 {index} 段 {exc}") from exc
                    if kind in ("local", "say") and not any(data):
                        raise RuntimeError(f"第 {index} 段语音引擎只返回了静音")
                    length = len(data) // 2
                    wav.writeframesraw(data)
                else:
                    length = round(RATE * _estimate(text))
                    _zeros(wav, length)
                cursor += length
                pause = _seconds(scene.get("pause", 0.65 if index == len(scenes) else 0.18))
                if pause > ((2**32 - 37) // 2 - cursor) / RATE:
                    raise ValueError(f"第 {index} 段后将超过标准 WAV 的 4 GiB 限制")
                target = cursor + round(pause * RATE)
                end = max(frame + 1, math.ceil(target * fps / RATE))
                timeline.append(dict(start_frame=frame, end_frame=end, speech_end=cursor / RATE, mode=kind))
                frame = end
                boundary = round(frame * RATE / fps)
                _zeros(wav, boundary - cursor)
                cursor = boundary
        draft.replace(final)
    return timeline, final
