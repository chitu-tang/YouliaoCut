"""把本地 SRT 和同一条录音或有声视频转换为可编辑的项目 JSON。

python from_srt.py captions.srt voice.wav -o project.json --title "我的故事"
python from_srt.py captions.srt take.mp4 -o cut.json --video --max-gap 0.8

保留首条字幕开头到末条字幕末尾的音频。默认保留全部内部停顿，
只在字幕间隙内向前找最近的整帧切点。重叠的字幕合并，不重复播放。
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
from pathlib import Path

_TIME = r"(\d+):([0-5]\d):([0-5]\d)[,.](\d{1,3})"
_TIMING = re.compile(_TIME + r"\s*-->\s*" + _TIME + r"(?:\s+.*)?")
_RATE = 24000  # 与 voice.prepare 的采样率一致，24 / 25 / 30 fps 每帧均为整数个样本。


def _samples(fields):
    h, m, s, fraction = fields
    ms = (int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(fraction.ljust(3, "0"))
    return ms * (_RATE // 1000)


def read_srt(path):
    """读取 UTF-8 或带 BOM 的 UTF-16 SRT，返回 (起始采样点, 结束采样点, 字幕)。"""
    raw = Path(path).read_bytes()
    codec = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    data = raw.decode(codec).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not data:
        raise ValueError("字幕为空")
    cues = []
    for n, block in enumerate(re.split(r"\n[ \t]*\n+", data), 1):
        lines = [s.strip() for s in block.strip().splitlines()]
        if lines and lines[0].isdigit():
            lines.pop(0)
        timing = _TIMING.fullmatch(lines[0]) if lines else None
        if not timing or any("-->" in line for line in lines[1:]):
            raise ValueError(f"第 {n} 条时间码无效，请用空行分隔每条字幕")
        fields = timing.groups()
        start, end = _samples(fields[:4]), _samples(fields[4:])
        if end <= start or (cues and start < cues[-1][0]):
            raise ValueError(f"第 {n} 条时间倒置或不按开始时间排序")
        text = " ".join(lines[1:])
        text = re.sub(r"</?(?:b|i|u|s|font)(?:\s[^>]*)?>", "", text, flags=re.I)
        text = html.unescape(text).strip()
        if not text:
            raise ValueError(f"第 {n} 条没有字幕文字")
        cues.append((start, end, text))
    return cues


def _local(path, base):
    raw = str(path)
    if re.match(r"^(?:[a-zA-Z][\w+.-]*:|[/\\]{2})", raw):
        raise ValueError("只能使用本地素材")
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise ValueError(f"请将输入文件放到输出 JSON 所在目录或其子目录内 {path}")
    return resolved


def build_project(captions, media, output, *, title=None, video=False, max_gap=None, fps=24):
    """建立项目数据，不写入文件。max_gap 为字幕间停顿上限秒数，None 表示全部保留。"""
    if fps not in (24, 25, 30):
        raise ValueError("帧率请选择 24、25 或 30")
    if max_gap is not None and (not math.isfinite(max_gap) or max_gap < 0):
        raise ValueError("--max-gap 必须是非负的有限秒数")
    base = Path(output).parent.resolve()
    path = _local(captions, base)
    track = _local(media, base).relative_to(base).as_posix()
    cues = read_srt(path)
    groups = []
    for start, end, text in cues:
        if groups and groups[-1][1] > start:
            previous, finish, words = groups.pop()
            groups.append((previous, max(end, finish), words + " " + text))
        else:
            groups.append((start, end, text))

    frame = _RATE // fps
    scenes = []
    source_start = groups[0][0]
    for i, (spoken_start, spoken_end, text) in enumerate(groups):
        next_start = groups[i + 1][0] if i + 1 < len(groups) else spoken_end
        gap = next_start - spoken_end
        kept = gap if max_gap is None or gap / _RATE <= max_gap else int(max_gap * _RATE)
        # 只在空隙中切。不能整帧切时保留原样，渲染器向右补静音，绝不削掉尾字。
        limit = spoken_end + kept
        edge = source_start + ((limit - source_start) // frame) * frame
        source_end = edge if edge >= spoken_end else limit
        # 字幕时码相对每个剪出的片段，拖动镜头后仍可准确入画、消失。
        scene = dict(text=text, start=source_start / _RATE, end=source_end / _RATE, pause=0,
                     caption_start=(spoken_start - source_start) / _RATE,
                     caption_end=(spoken_end - source_start) / _RATE)
        if video:
            scene.update(video=track, video_start=scene["start"])
        scenes.append(scene)
        # 整帧切点到下一条字幕之间的余量归入下一段，保留原声的连续性。
        source_start = source_end + (gap - kept)

    return dict(title=title or path.stem, channel="我的频道", fps=fps, track=track, scenes=scenes)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("captions", help="本地 SRT 文件")
    parser.add_argument("media", help="与字幕同一时间轴的本地音频或有声视频")
    parser.add_argument("-o", "--output", type=Path, required=True, help="新建的 .json 文件，已有文件不会覆盖")
    parser.add_argument("--title", help="项目标题，默认使用字幕文件名")
    parser.add_argument("--video", action="store_true", help="同步剪辑同一文件的画面")
    parser.add_argument("--max-gap", type=float, help="最多保留多少秒的字幕间隙，默认全保留")
    parser.add_argument("--fps", choices=(24, 25, 30), type=int, default=24, help="输出帧率，默认 24")
    args = parser.parse_args(argv)
    try:
        if args.output.suffix.lower() != ".json":
            raise ValueError("输出文件名应以 .json 结尾")
        project = build_project(args.captions, args.media, args.output, title=args.title,
                                video=args.video, max_gap=args.max_gap, fps=args.fps)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(project, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except FileExistsError:
        parser.error(f"已有文件 {args.output}，请换一个输出名")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"已导入 {len(project['scenes'])} 段，保存到 {args.output}。仅保留首条到末条字幕覆盖的时间范围。")
    if args.max_gap is not None:
        print("已按字幕间隔缩短停顿。字幕之外可能仍有人声，请试听接缝。")


if __name__ == "__main__":
    main()
