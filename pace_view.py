"""Offline, read-only tour of the actual decisions made for one film."""
from __future__ import annotations
import json
from pathlib import Path

SOUNDS = {'tap': '轻叩', 'snap': '轻扣', 'sweep': '掠过', 'paper': '翻纸',
          'drop': '水滴', 'air': '气流', 'off': '不加拟音'}


def _notes(report):
    counts = report['summary']
    stage = '配音预览' if report['preview'] else '交付版'
    mode = '只分析' if report['mode'] == 'report' else '自动编排'
    yield f"{report['title']}    /    导演手记"
    yield f"{stage}    {mode}    {report['seconds']:.2f} 秒    {report['fps']} 帧/秒"
    yield (f"共 {counts['shots']} 镜。精简 {counts['trimmed']} 镜，减少 {counts['saved_chars']} 字。"
           f"{counts['holds']} 镜定格，安排 {counts['sounds']} 处拟音。")
    if report.get('question'):
        yield '观众的问题    ' + report['question']
    if report.get('payoff'):
        yield '这期的回答    ' + report['payoff']
    yield '用浏览器打开同目录的「导演台.html」逐镜核对。时间从全片开头计算。'
    yield '这些记录说明怎么剪，不能用来推断实际观看时长或完播率。'
    for note in report.get('warnings', []):
        yield '复看    ' + note
    for row in report['shots']:
        yield ''
        yield (f"第 {row['shot']} 镜    {row['label']}    "
               f"{row['start']:.2f} 至 {row['end']:.2f} 秒")
        yield '看点    ' + row['focus']
        if row.get('original') and row['original'] != row['text']:
            yield '原稿    ' + row['original']
        yield '口播    ' + row['text']
        if row.get('candidate') and not row.get('used'):
            yield '未采用短稿    ' + row['candidate']
        if row.get('trim_reason'):
            yield '取舍    ' + row['trim_reason']
        yield f"重点    {row['accent']:.2f} 秒    本镜第 {row['cue']} 条字幕"
        yield f"镜尾    定格 {row['hold']:.2f} 秒    {row['reason']}"
        fx = row['sound']
        sound = SOUNDS.get(fx['name'], fx['name'])
        if fx.get('at') is not None and fx['name'] != 'off':
            sound += f"    {fx['at']:.2f} 秒开始，持续 {fx['duration']:.3f} 秒"
        yield f"拟音    {sound}    {fx['reason']}"
        for note in row.get('warnings', []):
            yield '复看    ' + note


def write(folder, report):
    """Render only local assets. Do not embed source paths or load project scripts."""
    folder = Path(folder)
    build = folder / 'build'
    preview = report['preview']
    # cut.preview_sheet uses 14 rows of three thumbnails per page.
    pages = (len(report['shots']) + 41) // 42 if preview else 0
    media = {
        'sheets': [(build / ('storyboard.jpg' if i == 0 else f'storyboard-{i+1}.jpg')).is_file()
                   for i in range(pages)],
        'audio': ('mix' if (build / 'mix.wav').is_file() else
                  'narration' if (build / 'narration.wav').is_file() else None) if preview else None,
    }
    template = Path(__file__).with_name('pace_desk.html').read_text(encoding='utf-8')
    payload = json.dumps(dict(report=report, media=media, sounds=SOUNDS),
                         ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    notes = '\n'.join(_notes(report)) + '\n'
    (folder / '导演台.html').write_text(template.replace('__PACE_DATA__', payload), encoding='utf-8')
    (folder / '导演手记.txt').write_text(notes, encoding='utf-8')
