"""Opt-in, one local ComfyUI API job. Never imported by the rendering pipeline."""
from __future__ import annotations

import argparse
import http.client
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from urllib.parse import urlencode
import uuid

from media_library import digest, phrase, terms
from media_render import IMAGES, VIDEOS, inspect_asset
from runtime_env import activate

MARK = '{{PROMPT}}'
# No custom nodes, file/URL inputs, code, credentials or partner API nodes.
# Strip UI metadata. Send only explicitly supported core-node fields.
_FIELDS = {
    'CheckpointLoaderSimple': 'ckpt_name',
    'UNETLoader': 'unet_name weight_dtype',
    'CLIPLoader': 'clip_name type device',
    'DualCLIPLoader': 'clip_name1 clip_name2 type device',
    'VAELoader': 'vae_name',
    'CLIPTextEncode': 'clip text',
    'FluxGuidance': 'conditioning guidance',
    'ModelSamplingSD3': 'model shift',
    'EmptyLatentImage': 'width height batch_size',
    'EmptySD3LatentImage': 'width height batch_size',
    'EmptyHunyuanLatentVideo': 'width height length batch_size',
    'KSampler': 'model seed steps cfg sampler_name scheduler positive negative latent_image denoise',
    'KSamplerAdvanced': 'model add_noise noise_seed steps cfg sampler_name scheduler positive negative '
                        'latent_image start_at_step end_at_step return_with_leftover_noise',
    'VAEDecode': 'samples vae',
    'VAEDecodeTiled': 'samples vae tile_size overlap temporal_size temporal_overlap',
    'CreateVideo': 'images fps',
    'SaveImage': 'images filename_prefix',
    'SaveWEBM': 'images filename_prefix codec fps crf',
    'SaveVideo': 'video filename_prefix format codec format.codec format.codec.encoding '
                 'format.codec.encoding.crf codec.encoding codec.encoding.crf',
}
_OUTPUTS = {'SaveImage': 'ai_image', 'SaveVideo': 'ai_video', 'SaveWEBM': 'ai_video'}
_SENSITIVE = re.compile(r'://|\b(?:file|embedding):|\b(?:sk-[\w-]{12,}|bearer\s+|'
                        r'(?:api[_ -]?key|token|password|secret|authorization)\s*[:=])', re.I)


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 << 20:
        raise ValueError('请提供不超过 2 MiB 的本地 JSON 普通文件')
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError('JSON 顶层应为对象')
    return data


def pick(data, shot=None, cue=None):
    tasks = data.get('tasks')
    if not isinstance(tasks, list) or any(not isinstance(t, dict) for t in tasks):
        raise ValueError('需要包含 tasks 列表的生成任务.json')
    matches = [t for t in tasks if (shot is None or shot == t.get('shot'))
               and (cue is None or cue == t.get('cue'))]
    if len(matches) != 1:
        raise ValueError('一次只生成一项。请核对任务单，用 --shot 镜号 --cue 字幕号 选中一项')
    t = matches[0]
    if (any(type(t.get(k)) is not int or not 1 <= t[k] <= 99999 for k in ('shot', 'cue'))
            or t.get('kind') not in ('ai_image', 'ai_video')):
        raise ValueError('请检查任务的 shot、cue 和 kind')
    return dict(shot=t['shot'], cue=t['cue'], kind=t['kind'],
                prompt=phrase(t.get('prompt'), 1024), tags=terms(t.get('tags', [])))


def _value(key, value, nodes):
    if isinstance(value, list):
        if (len(value) != 2 or not isinstance(value[0], str) or value[0] not in nodes
                or type(value[1]) is not int or not 0 <= value[1] <= 15):
            raise ValueError('无效的工作流连线')
    elif isinstance(value, str):
        if len(value) > 4096 or _SENSITIVE.search(value) or '\0' in value:
            raise ValueError('请移除链接、密钥、外部引用或过长文本')
        if key.endswith(('_name', '_name1', '_name2')) and key != 'sampler_name':
            if not re.fullmatch(r'[\w .+-]+\.safetensors', value):
                raise ValueError('只支持模型目录中的单个 .safetensors 文件名')
    elif type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('不支持这个工作流参数类型')
    bounds = {'batch_size': 1, 'steps': 200, 'width': 4096, 'height': 4096, 'length': 241}
    if key in bounds and (type(value) is not int or not 1 <= value <= bounds[key]):
        raise ValueError('每次仅支持一项输出，请检查分辨率、步数、长度与 batch_size')


def prepare(workflow, task, prefix):
    """Validate an API-format graph and replace literal text only on the positive branch."""
    if not 1 <= len(workflow) <= 64 or _SENSITIVE.search(task['prompt']):
        raise ValueError('请检查提示词与工作流大小')
    graph, targets, saves = {}, [], []
    for node_id, node in workflow.items():
        if (not re.fullmatch(r'[0-9]{1,12}', node_id) or not isinstance(node, dict)
                or set(node) - {'inputs', 'class_type', '_meta'}
                or not isinstance(node.get('inputs'), dict)):
            raise ValueError('需要导出为 API 格式的纯本地工作流')
        name = node.get('class_type')
        if (not isinstance(name, str) or name not in _FIELDS
                or set(node['inputs']) - set(_FIELDS[name].split())):
            raise ValueError('含未支持的节点或字段。请用 GENERATE.md 所列的本机内置节点')
        inputs = node['inputs'].copy()
        graph[node_id] = dict(class_type=name, inputs=inputs)
        for key, value in inputs.items():
            _value(key, value, workflow)
            if isinstance(value, str) and MARK in value:
                if name != 'CLIPTextEncode' or key != 'text' or value.count(MARK) != 1:
                    raise ValueError(f'请仅在正向 CLIPTextEncode 的 text 中写一次 {MARK}')
                targets.append(node_id)
                inputs[key] = value.replace(MARK, task['prompt'])
        if name in _OUTPUTS:
            saves.append(node_id)
            inputs['filename_prefix'] = prefix  # Ignore arbitrary output paths.
    if len(saves) != 1 or _OUTPUTS[graph[saves[0]]['class_type']] != task['kind']:
        raise ValueError('输出节点须唯一，图片用 SaveImage，视频用 SaveVideo 或 SaveWEBM')

    def upstream(link):
        seen = set()
        todo = [link]
        while todo:
            edge = todo.pop()
            if isinstance(edge, list) and edge[0] not in seen:
                seen.add(edge[0])
                todo.extend(graph[edge[0]]['inputs'].values())
        return seen

    branch = upstream([saves[0], 0])
    samplers = [graph[k]['inputs'] for k in branch if graph[k]['class_type'].startswith('KSampler')]
    if (len(targets) != 1 or not any(targets[0] in upstream(s.get('positive')) for s in samplers)
            or any(targets[0] in upstream(s.get('negative')) for s in samplers)):
        raise ValueError(f'正向提示词必须连接输出，并且只含一个 {MARK}。请检查正负向连线')
    return {k: v for k, v in graph.items() if k in branch}, saves[0]


def _request(port, path, body=None, *, dest=None, limit=4 << 20):
    """Direct loopback only. http.client does not follow redirects or read proxy settings."""
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        if body is None:
            conn.request('GET', path)
        else:
            conn.request('POST', path, json.dumps(body, allow_nan=False).encode(),
                         {'Content-Type': 'application/json'})
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError(f'本机 ComfyUI 返回 HTTP {reply.status}，未重试或跳转')
        if dest is None:
            raw = reply.read(limit + 1)
            if len(raw) <= limit:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            raise ValueError('本机 ComfyUI 响应异常或过大')
        with dest.open('xb') as f:
            while chunk := reply.read(1 << 20):
                if f.tell() + len(chunk) > limit:
                    raise ValueError('生成文件过大')
                f.write(chunk)
    finally:
        conn.close()


def _result(port, job, output, prefix, kind):
    until = time.monotonic() + 1800
    while time.monotonic() < until:
        history = _request(port, '/history/' + job)
        if job not in history:
            time.sleep(2)
            continue
        entry = history[job]
        status = entry['status']
        if status.get('status_str') != 'success' or status.get('completed') is not True:
            raise ValueError('生成未成功，请检查本机 ComfyUI 队列')
        # Core SaveVideo also uses "images" in its history entry.
        files = entry['outputs'][output]['images']
        if not isinstance(files, list) or len(files) != 1 or not isinstance(files[0], dict):
            raise ValueError('工作流必须只返回一件素材')
        file = files[0]
        name = file['filename']
        if (file.get('type') != 'output' or file.get('subfolder', '') != ''
                or not isinstance(name, str) or not re.fullmatch(prefix + r'_[0-9]+_?\.[a-zA-Z0-9]+', name)
                or Path(name).suffix.lower() not in (IMAGES if kind == 'ai_image' else VIDEOS)):
            raise ValueError('输出名称、目录或类型与当前任务不符')
        return name
    raise ValueError('已等待 30 分钟，生成可能仍在运行')


def _submit(port, out, graph, output, task, prefix):
    out.mkdir(parents=True, exist_ok=True)
    if out.is_symlink() or not out.is_dir():
        raise ValueError('请指定普通输出文件夹')
    job = _request(port, '/prompt', {'prompt': graph})['prompt_id']
    if not isinstance(job, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', job):
        raise ValueError('任务编号异常')
    print('已提交到本机 ComfyUI，任务编号', job, flush=True)
    name = _result(port, job, output, prefix, task['kind'])
    final = out / (prefix + Path(name).suffix.lower())
    side = final.with_name(final.name + '.json')
    with tempfile.TemporaryDirectory(dir=out) as folder:
        tmp = Path(folder) / final.name
        query = urlencode(dict(filename=name, subfolder='', type='output'))
        _request(port, '/view?' + query, dest=tmp, limit=(64 if task['kind'] == 'ai_image' else 512) << 20)
        info = inspect_asset(tmp, task['kind'])
        meta = dict(kind=task['kind'], title=task['prompt'][:120], tags=task['tags'],
                    source=f'本机 ComfyUI 任务 {job}', author='待确认生成者',
                    license='待确认模型及生成结果的使用许可', reviewed=False,
                    sha256=digest(tmp), warnings=info['warnings'],
                    shot=task['shot'], cue=task['cue'])
        # A media scan must never see a generated asset without its review gate.
        with side.open('x', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        with tmp.open('rb') as src, final.open('xb') as dst:
            shutil.copyfileobj(src, dst)
    return final


def main(argv=None):
    cli = argparse.ArgumentParser(description='一次只向受信任的本机离线 ComfyUI 提交一项生成任务')
    cli.add_argument('tasks', type=Path, help='生成任务.json')
    cli.add_argument('workflow', type=Path, help='本机已验证的 API 工作流 JSON')
    cli.add_argument('--shot', type=int, help='镜号')
    cli.add_argument('--cue', type=int, help='该镜内字幕号')
    cli.add_argument('--out', type=Path, default=Path('我的素材'), help='候选素材目录')
    cli.add_argument('--port', type=int, default=8188, help='127.0.0.1 端口')
    cli.add_argument('--confirm-local', action='store_true',
                     help='已审查提示词、模型和本机工作流，确认离线运行、无付费节点并提交一次')
    args = cli.parse_args(argv)
    try:
        if not 1024 <= args.port <= 65535:
            raise ValueError('本机端口范围为 1024 至 65535')
        task = pick(read_json(args.tasks), args.shot, args.cue)
        prefix = f"ai_{task['shot']:03}_{task['cue']:02}_{uuid.uuid4().hex[:12]}"
        graph, output = prepare(read_json(args.workflow), task, prefix)
        print(f"镜头 {task['shot']} / 字幕 {task['cue']} / {task['kind']} / 本机端口 {args.port}")
        print('本机服务和工作流本身可能联网或产生费用。请仅使用已核实的离线模型和工作流。')
        if not args.confirm_local:
            print('仅完成文件预检，没有连接服务。核实后加 --confirm-local 提交一次。')
            return 0
        activate()
        final = _submit(args.port, args.out, graph, output, task, prefix)
        print('候选素材', final)
        print('核看成品及授权，填写相邻 .json 的 author、license，再将 reviewed 改为 true。')
        return 0
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError,
            AttributeError, RecursionError, OverflowError) as exc:
        reason = str(exc) if type(exc) is ValueError else '请检查 JSON 文件、本机服务、端口和输出目录'
        print('未完成。' + reason, file=sys.stderr)
        if args.confirm_local:
            print('没有自动重试。如已提交，请先看本机队列和历史，避免重复生成。', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
