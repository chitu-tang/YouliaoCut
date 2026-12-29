"""Decode a single local asset, without opening playlists, URLs or source audio."""
from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import threading

from PIL import Image, ImageFilter, ImageOps, ImageStat

SIZE = (1920, 1080)
IMAGES = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}
VIDEOS = {'.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi'}
_MAX_PIXELS = 36_000_000
# FFmpeg receives a seekable regular file as stdin. It is never given a path
# or permission to open another file. Limit demuxers even for renamed inputs.
_SAFE = ['-v', 'error', '-max_alloc', str(256 << 20), '-max_pixels', str(_MAX_PIXELS),
         '-protocol_whitelist', 'fd', '-format_whitelist',
         'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi']


def _number(x, limit):
    return type(x) in (float, int) and 0 <= x <= limit


def _file(path, kind, start):
    p = Path(path)
    if not _number(start, 86400):
        raise ValueError('素材起点应为非负秒数，最多一天')
    if p.is_symlink() or not p.is_file():
        raise ValueError(f'请提供本地普通文件 {p.name}')
    picture = p.suffix.lower() in IMAGES
    if picture and kind in ('photo', 'ai_image', 'screen'):
        if start:
            raise ValueError('图片无需视频起点')
    elif p.suffix.lower() not in VIDEOS or kind not in ('footage', 'ai_video', 'screen'):
        raise ValueError(f'类型与格式不匹配或暂不支持 {p.name}')
    if not 0 < p.stat().st_size <= (64 << 20 if picture else 4 << 30):
        raise ValueError(f'{p.name} 为空或过大。图片上限 64 MiB，视频上限 4 GiB')
    return p, picture


def _bounds(w, h):
    if min(w, h) < 2 or max(w, h) > 8192 or w*h > _MAX_PIXELS:
        raise ValueError('素材尺寸超出范围，单边 2 到 8192 像素，最多 3600 万像素')


def _photo(p):
    try:
        with Image.open(p, formats=('JPEG', 'PNG', 'WEBP', 'BMP')) as im:
            _bounds(*im.size)
            if getattr(im, 'is_animated', False):
                raise ValueError('请先将动图导出为视频')
            src = ImageOps.exif_transpose(im)
            if 'A' in src.getbands() or 'transparency' in src.info:
                src = src.convert('RGBA')
                back = Image.new('RGB', src.size, '#142039')
                back.paste(src, mask=src.getchannel('A'))
                return back
            return src.convert('RGB')
    except (Image.DecompressionBombError, SyntaxError, OSError, EOFError) as exc:
        raise ValueError(f'无法解码图片 {p.name}') from exc


def _capture(p, cmd):
    try:
        with p.open('rb') as source:
            return subprocess.run(cmd, stdin=source, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, check=True, timeout=25).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f'不能读取 {p.name}。请检查视频文件和支持 fd 输入的 FFmpeg / ffprobe') from exc


def _probe(p, start):
    raw = _capture(p, ['ffprobe', *_SAFE, '-select_streams', 'V:0', '-show_entries',
                       'stream=width,height,duration,sample_aspect_ratio:stream_side_data=rotation:format=duration',
                       '-of', 'json', 'fd:'])
    try:
        obj = json.loads(raw)
        stream = obj['streams'][0]
        w, h = int(stream['width']), int(stream['height'])
        duration = float(stream.get('duration') or obj['format']['duration'])
        rotation = next((int(side['rotation']) for side in stream.get('side_data_list', [])
                         if 'rotation' in side), 0)
        sar = stream.get('sample_aspect_ratio', '1:1')
        a, b = (1, 1) if sar in ('0:1', 'N/A') else map(int, sar.split(':'))
        ratio = a/b
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError(f'无有效视频流或时长 {p.name}') from exc
    _bounds(w, h)
    if not math.isfinite(duration) or not start < duration:
        raise ValueError(f'视频起点超出片长 {p.name}')
    if rotation % 90 or not 0.1 <= ratio <= 10:
        raise ValueError('请先将视频转成正常方向的方形像素画面')
    if rotation % 180:
        w, h, ratio = h, w, 1/ratio
    return w, h, duration, ratio


def _cmd(start, vf, count):
    return ['ffmpeg', '-nostdin', '-xerror', *_SAFE, '-threads', '2', '-ss', f'{start:.6f}',
            '-i', 'fd:', '-map', '0:V:0', '-an', '-sn', '-dn', '-filter_threads', '2',
            '-vf', vf, '-frames:v', str(count), '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']


def inspect_asset(path: Path, kind: str, start=0.0):
    """Read the oriented dimensions and check the first half-second for low-detail frames."""
    p, still = _file(path, kind, start)
    if still:
        photo = _photo(p)
        w, h = photo.size
        duration = None
        samples = [photo.resize((96, 54))]
    else:
        w, h, duration, _ = _probe(p, start)
        raw = _capture(p, _cmd(start, 'fps=2:start_time=0:eof_action=pass,scale=96:54', 2))
        unit = 96 * 54 * 3
        if not raw or len(raw) % unit:
            raise ValueError(f'指定起点没有可读画面 {p.name}')
        samples = [Image.frombytes('RGB', (96, 54), raw[j:j+unit]) for j in range(0, len(raw), unit)]
    warnings = []
    if min(w, h) < 480:
        warnings.append('短边不足 480 像素，放大后可能模糊')
    for sample in samples:
        stats = ImageStat.Stat(sample.convert('L'))
        low,high = stats.extrema[0]
        if high-low < 5:
            warnings.append('起始画面接近纯色，跳过此入点')
        if stats.mean[0] < 9 and high < 128:
            warnings.append('起始画面接近黑帧，请检查素材或入点')
        elif stats.mean[0] > 248 and low > 127:
            warnings.append('起始画面接近白帧，请检查素材或入点')
        elif stats.stddev[0] < 4:
            warnings.append('起始画面对比度很低，请核看细节')
    return dict(width=w, height=h, duration=duration, warnings=list(dict.fromkeys(warnings)))


def _box(width, height, focus, ratio=1., zoom=1.):
    """Largest 16:9 rectangle at the requested focal point in input coordinates."""
    scale = min(width*ratio/SIZE[0], height/SIZE[1]) / zoom
    w, h = scale*SIZE[0]/ratio, scale*SIZE[1]
    left = max(0., min(width-w, width*focus[0] - w/2))
    top = max(0., min(height-h, height*focus[1] - h/2))
    return left, top, min(width, left+w), min(height, top+h)


def _inside(w, h, ratio=1.):
    scale = min(SIZE[0]/(w*ratio), SIZE[1]/h)
    return max(1, round(w*ratio*scale)), max(1, round(h*scale))


def _matte(front):
    if front.size == SIZE:
        return front
    thumb = ImageOps.fit(front, (128, 72), Image.Resampling.BILINEAR)
    soft = thumb.filter(ImageFilter.GaussianBlur(6))
    soft = Image.blend(soft, Image.new('RGB', soft.size, '#0A172B'), .48)
    result = soft.resize(SIZE, Image.Resampling.BILINEAR)
    result.paste(front, ((SIZE[0]-front.width)//2, (SIZE[1]-front.height)//2))
    return result


def _movie(p, n, fps, start, fit, focus, offset):
    w, h, _, ratio = _probe(p, start)
    # Skip at native resolution before upscaling. A preview past the end of
    # a short clip still has the same held frame as the full render.
    vf = [f'fps={fps}:start_time=0:eof_action=pass']
    if offset:
        vf.extend((f'tpad=stop_mode=clone:stop={offset}', f'trim=start_frame={offset}'))
    if fit == 'cover':
        x, y, right, bottom = (round(x) for x in _box(w, h, focus, ratio))
        if right <= x or bottom <= y:
            raise ValueError('视频过窄，请保留全图')
        vf.append(f'crop={right-x}:{bottom-y}:{x}:{y}:exact=1')
        size = SIZE
    else:
        size = _inside(w, h, ratio)
    vf.extend((f'scale={size[0]}:{size[1]}', 'setsar=1'))
    cmd = _cmd(start, ','.join(vf), n-offset)
    unit = size[0]*size[1]*3
    try:
        with p.open('rb') as source, subprocess.Popen(
                cmd, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            timer = threading.Timer(60 + n/fps*5, proc.kill)
            timer.daemon = True
            timer.start()
            last = None
            try:
                for i in range(offset, n):
                    raw = proc.stdout.read(unit)
                    if not raw:
                        if last is None or proc.wait(timeout=10):
                            raise ValueError(f'无法读取视频帧 {p.name}')
                        for _ in range(i, n):
                            yield last.copy()
                        return
                    if len(raw) != unit:
                        raise ValueError(f'视频帧不完整 {p.name}')
                    last = _matte(Image.frombytes('RGB', size, raw))
                    yield last.copy()
                if proc.wait(timeout=10):
                    raise ValueError(f'视频解码失败 {p.name}')
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f'视频处理超时或失败 {p.name}') from exc


def frames(path, kind, n, fps, *, start=0.0, fit='cover', focus=(.5, .5),
           motion='still', offset=0, zoom=1.):
    """Yield frames [offset,n) as independent RGB images. Only photos in cover mode move."""
    if (type(n) is not int or type(fps) is not int or type(offset) is not int
            or not 1 <= fps <= 60 or not 0 <= offset <= n or not 1 <= n <= fps*600):
        raise ValueError('素材帧范围或帧率不合法，单镜最多 10 分钟')
    if (fit not in ('cover', 'contain') or motion not in ('still', 'push', 'pull')
            or not isinstance(focus, (list, tuple)) or len(focus) != 2
            or not all(_number(a, 1) for a in focus)):
        raise ValueError('素材裁切、焦点或推拉参数错误')
    if not _number(zoom, 2.5) or zoom < 1:
        raise ValueError('照片放大倍数为 1 到 2.5')
    p, still = _file(path, kind, start)
    if n == offset:
        return
    if not still:
        yield from _movie(p, n, fps, start, fit, focus, offset)
        return
    im = _photo(p)
    if fit == 'contain':
        base = _matte(im.resize(_inside(*im.size), Image.Resampling.LANCZOS))
    elif motion == 'still':
        base = im.resize(SIZE, Image.Resampling.LANCZOS, box=_box(*im.size, focus, zoom=zoom))
    else:
        for j in range(offset, n):
            t = j/max(1, n-1)
            u = t*t*(3-2*t)
            scale = zoom*(1 + .075*(u if motion == 'push' else 1-u))
            yield im.resize(SIZE, Image.Resampling.BICUBIC, box=_box(*im.size, focus, zoom=scale))
        return
    for _ in range(offset, n):
        yield base.copy()
