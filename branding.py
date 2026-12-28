"""Resolve optional local attribution. The public package ships without a name."""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent
SETTING = '署名.txt'
MAX_NAME = 22


def _read(root):
    path = root / SETTING
    if path.is_symlink():
        raise ValueError(f'{SETTING} 请使用普通文本文件，不能是快捷链接')
    if not path.exists():
        return ''
    if not path.is_file() or path.stat().st_size > 1024:
        raise ValueError(f'{SETTING} 请只写一行名字，清空可取消署名')
    try:
        return path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{SETTING} 请另存为 UTF-8 纯文本') from exc


def _name(value, source):
    if not isinstance(value, str):
        raise ValueError(f'{source} 的署名应填文字，留空可取消署名')
    name = value.strip()
    if not name:
        return ''
    if len(name) > MAX_NAME or not name.isprintable():
        raise ValueError(f'{source} 的署名请控制在一行、{MAX_NAME} 个字符以内')
    import diagram
    missing = diagram.missing_glyphs(name)
    if missing:
        raise ValueError(f'{source} 的署名里有随包字体无法显示的字符 {missing}，请换用常用字')
    return name


def resolve(data, override=None, *, root=None):
    """Freeze the chosen name in an editable copy without modifying the source."""
    if override is not None:
        name = _name(override, '--channel')
    elif 'channel' in data:
        name = _name(data['channel'], '工程 channel')
    else:
        name = _name(_read(ROOT if root is None else root), SETTING)
    result = dict(data, channel=name)
    if 'scenes' in data:
        result['scenes'] = list(data['scenes'])
    # Preserve explicit per-shot names on older projects. CLI flags apply to every shot.
    for i, scene in enumerate(data.get('scenes', [])):
        if not isinstance(scene, dict) or 'channel' not in scene:
            continue
        revised = scene.copy()
        if override is not None:
            del revised['channel']
        else:
            revised['channel'] = _name(scene['channel'], f'第 {i+1} 镜 channel')
        result['scenes'][i] = revised
    return result
