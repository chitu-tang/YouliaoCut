"""Write the offline voice console from final media and phrase timings."""
from __future__ import annotations

import json
from pathlib import Path
import wave

import numpy as np

from pace_view import SOUNDS


def _peaks(path):
    """PCM peak envelope at 10 ms resolution. Never embed the recording itself."""
    if not path.is_file():
        return []
    peaks = []
    try:
        with wave.open(str(path), 'rb') as src:
            if src.getsampwidth() != 2 or src.getnchannels() != 1 or src.getframerate() % 100:
                return []
            block = src.getframerate() // 100
            if not block:
                return []
            while raw := src.readframes(block * 1000):
                pcm = np.frombuffer(raw, dtype='<i2').astype(np.int32)
                pcm = np.pad(pcm, (0, -len(pcm) % block))
                values = np.abs(pcm.reshape(-1, block)).max(axis=1)
                peaks.extend(((values * 255 + 16384) // 32768).tolist())
    except (OSError, EOFError, ValueError, wave.Error):
        return []
    return peaks


def _notes(report):
    summary = report['summary']
    yield report['title'] + '    /    配音手记'
    yield ('预览' if report['preview'] else '交付版') + f"    {report['seconds']:.2f} 秒    {report['fps']} 帧/秒"
    speaker = report['speaker']
    if report.get('sid') is not None:
        speaker += f"（音色 {report['sid']}）"
    yield f"配音    {report['engine']}    {speaker}    {report['style']}"
    yield (f"{summary['shots']} 镜    {summary['phrases']} 个意群    "
           f"{summary['breaks']} 处停顿    {summary['sounds']} 处拟音")
    yield '用浏览器打开同目录的「配音台.html」逐句试听。意群按说话的意思划分，和字幕可以不同。'
    yield '时间从全片开头计算。语气、速度、音高、增益和句后停顿是配音安排，听感请复听确认。'
    for note in report.get('warnings', []):
        yield '全片复听    ' + note
    for shot in report['shots']:
        yield ''
        yield (f"第 {shot['shot']} 镜    {shot['start']:.3f} 至 {shot['end']:.3f} 秒"
               f"    {shot['delivery']}")
        yield '口播    ' + shot['text']
        if shot.get('reason'):
            yield '处理    ' + shot['reason']
        for i, phrase in enumerate(shot['phrases'], 1):
            yield (f"  {i:02}    {phrase['start']:.3f} 至 {phrase['end']:.3f} 秒"
                   f"    {phrase['text']}")
            yield (f"        {phrase['tone']}    {phrase['speed']:.2f} 倍速"
                   f"    音高 {phrase['pitch']:+.2f} 半音    增益 {phrase['gain']:+.2f} dB"
                   f"    句后 {phrase['pause_ms']} 毫秒"
                   + ('    重读 ' + phrase['focus'] if phrase.get('focus') else ''))
        fx = shot.get('sound') or {}
        name = fx.get('name', 'off')
        line = '拟音    ' + SOUNDS.get(name, name)
        if name != 'off' and fx.get('at') is not None:
            line += f"    {fx['at']:.3f} 秒起    持续 {fx['duration']:.3f} 秒"
            if fx.get('anchor_frame') is not None:
                line += f"    对齐第 {fx['anchor_frame']} 帧（从 0 计）"
            if fx.get('duck_db') is not None and ' dB' not in fx.get('reason', ''):
                line += f"    避让人声 {fx['duck_db']:+.2f} dB"
        yield line + ('    ' + fx['reason'] if fx.get('reason') else '')
        for note in shot.get('warnings', []):
            yield '复听    ' + note


def write(folder, report):
    """Export a self-contained interface. All playable sources are project-relative."""
    folder = Path(folder)
    build = folder / 'build'
    media = {
        'film': not report['preview'] and (build / 'film.mp4').is_file(),
        'mix': (build / 'mix.wav').is_file(),
        'dry': (build / 'narration.wav').is_file(),
    }
    payload = json.dumps(dict(
        report=report, media=media, sounds=SOUNDS,
        dry=_peaks(build / 'narration.wav'), mix=_peaks(build / 'mix.wav'),
    ), ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
    template = Path(__file__).with_name('voice_desk.html').read_text(encoding='utf-8')
    (folder / '配音台.html').write_text(template.replace('__VOICE_DATA__', payload), encoding='utf-8')
    (folder / '配音手记.txt').write_text('\n'.join(_notes(report)) + '\n', encoding='utf-8')
