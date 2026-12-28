"""Picture-only edits on incoming frames. Audio, captions and duration stay in place."""
from __future__ import annotations

import math
import subprocess
from PIL import Image, ImageDraw, ImageFilter

import art

TYPES = {
    "cut": "直切", "dissolve": "叠化", "push_left": "左推",
    "push_right": "右推", "iris": "圆形揭幕", "wipe": "斜向擦除",
}
DEFAULT_SECONDS = .36


def validate(scene, index):
    """index is zero-based. Omission preserves cuts in old projects."""
    if "transition" not in scene:
        return
    spec = scene["transition"]
    where = f"第 {index + 1} 镜 transition"
    if not isinstance(spec, dict) or set(spec) - {"type", "seconds", "center"}:
        raise ValueError(f"{where} 只接受 type、seconds 和可选的 center")
    kind = spec.get("type")
    if not isinstance(kind, str) or kind not in TYPES:
        raise ValueError(f"{where}.type 可选 " + "、".join(TYPES))
    if index == 0 and kind != "cut":
        raise ValueError("第一镜没有上一镜可衔接，请省略 transition 或使用 cut")
    seconds = spec.get("seconds", 0 if kind == "cut" else DEFAULT_SECONDS)
    if type(seconds) not in (int, float) or not (
        seconds == 0 if kind == "cut" else .12 <= seconds <= .8
    ):
        raise ValueError(f"{where}.seconds 直切取 0，其他取 0.12 到 0.8 秒")
    if "center" in spec:
        center = spec["center"]
        if (kind != "iris" or not isinstance(center, list) or len(center) != 2
                or any(type(z) not in (int, float) or not 0 <= z <= hi
                       for z, hi in zip(center, (art.W, art.H)))):
            raise ValueError(f"{where}.center 仅用于 iris，格式为画幅内的 [x,y]")


def count(scene, fps, length):
    """Use at most half of a shot. Keep the rest entirely clear for the content."""
    spec = scene.get("transition")
    if not spec or spec["type"] == "cut" or length < 4:
        return 0
    return min(length // 2, round(spec.get("seconds", DEFAULT_SECONDS) * fps))


def blend(before, current, spec, fraction):
    """Composite clean 1920x1080 pictures, before adding this shot's overlays."""
    kind = spec["type"]
    if kind == "cut" or fraction >= 1:
        return current
    if fraction <= 0:
        return before.copy()
    u = art.ease(fraction)
    if kind == "dissolve":
        return Image.blend(before, current, u)
    w, h = current.size
    if kind in ("push_left", "push_right"):
        shift = round(w * u)
        if kind == "push_left":
            shift = -shift
        out = Image.new("RGB", (w, h))
        out.paste(before, (shift, 0))
        out.paste(current, (shift + (w if kind == "push_left" else -w), 0))
        return out
    mask = Image.new("L", (w, h))
    brush = ImageDraw.Draw(mask)
    if kind == "iris":
        x, y = spec.get("center", (art.W / 2, art.H / 2))
        x, y = x * w / art.W, y * h / art.H
        radius = u * (math.hypot(max(x, w - x), max(y, h - y)) + 8)
        brush.ellipse((x-radius, y-radius, x+radius, y+radius), fill=255)
    elif kind == "wipe":
        tilt = round(.16 * h)
        x = round((w + tilt) * u)
        brush.polygon([(-tilt, 0), (x, 0), (x-tilt, h), (-tilt, h)], fill=255)
    else:
        raise ValueError("未知转场")
    return Image.composite(current, before, mask.filter(ImageFilter.GaussianBlur(max(1, h / 360))))


def _positions(scene, fps):
    start = scene["timing"]["start_frame"]
    end = scene["timing"]["end_frame"]
    n = scene["transition_frames"]
    if n:
        return start - 1, start + n // 2 - 1, start + n - 1
    return start - 1, start, min(end - 1, start + round(.16 * fps))


def _decode(movie, indices):
    """One sequential pass through the muxed video, sampling by frame number."""
    predicate = "+".join(f"eq(n\\,{k})" for k in indices)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
           "-i", str(movie), "-an", "-map", "0:v:0",
           "-vf", f"select={predicate},scale=480:270:flags=lanczos",
           "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    size = 480 * 270 * 3
    shots = {}
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        for k in indices:
            raw = process.stdout.read(size)
            if len(raw) != size:
                raise RuntimeError(f"转场复核未能读取第 {k} 帧")
            shots[k] = Image.frombytes("RGB", (480, 270), raw)
        if process.stdout.read(1) or process.wait():
            raise RuntimeError("转场抽帧失败")
    return shots


def review(movie, info, out):
    """Show the actual encoded frames, including overlays, even on a cache hit."""
    scenes = info["scenes"]
    if len(scenes) < 2 or not any("transition" in s for s in scenes):
        return
    fps = info["fps"]
    joins = scenes[1:]
    # Bound the argument length and the number of thumbnails held in memory.
    for first in range(0, len(joins), 54):
        group = joins[first:first + 54]
        ids = sorted({k for scene in group for k in _positions(scene, fps)})
        thumbs = _decode(movie, ids)
        for offset in range(0, len(group), 6):
            rows = group[offset:offset+6]
            page = Image.new("RGB", (1500, 16 + len(rows) * 322), art.OUT)
            brush = ImageDraw.Draw(page)
            for row, scene in enumerate(rows):
                frames = scene["transition_frames"]
                kind = scene["transition"]["type"] if frames else "cut"
                number = scene["number"]
                y = 14 + 322 * row
                labels = [f"{number-1:02}  出镜", f"{TYPES.get(kind,'跟随物件')}  {frames} 帧", f"{number:02}  入镜"]
                for col, k in enumerate(_positions(scene, fps)):
                    x = 14 + 496 * col
                    page.paste(thumbs[k], (x, y))
                    text = f"{labels[col]}     {k / fps:.2f} s     #{k}"
                    art.say(brush, (x+4, y+292), text, 22, art.GOLD if col == 1 else art.PALE, 466, "lm")
            i = (first + offset) // 6 + 1
            name = "transitions.jpg" if i == 1 else f"transitions-{i}.jpg"
            page.save(out / name, quality=93, subsampling=0)
