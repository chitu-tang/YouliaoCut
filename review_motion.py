"""Review entrances in frame coordinates, once the voice and edit are known."""
from __future__ import annotations
import math
import motion
import rhythm


def node_at(scene, path):
    nodes = scene['draw']
    for k in path:
        node = nodes[k]
        nodes = node.get('children', [])
    return node


def protected(scene, path):
    return any(len(path)>len(p) and path[:len(p)]==p for p in scene.get('protected', ()))


def inspect(info, media):
    """Only retime independent reveals, never change trajectories or crop a cue."""
    fps = info['fps']
    issues = []
    for scene in info['scenes']:
        if scene.get('kind') != 'diagram':
            continue
        tm = scene['timing']
        first = tm['start_frame']
        last = motion.span(tm)
        if last < 1:
            continue
        clear = first + scene.get('transition_frames', 0)
        # For entrance effects only: reserve a short still at the cut.
        leave = tm['end_frame'] - 1 - math.ceil(fps * (scene.get('fade_out', 0)+.23))
        for detail in rhythm.actions(scene['draw'], first, last):
            path = detail['path']
            node = node_at(scene, path)
            kind = detail['type']
            name = rhythm.LABELS[kind]
            a, b = detail['start_frame'], detail['end_frame']
            length = b-a
            need = math.ceil(fps*(.24 if kind=='trace' else .18))
            enter = kind in ('slide', 'trace', 'pop')
            issue = None
            if not detail['usable']:
                issue = ('motion_hidden', f'{name}的动作和显示时间没有完整交集，实际只有 {max(0,length)} 帧')
            elif b <= clear and clear>first:
                issue = ('motion_join', f'{name}在转场内结束，转场后剩余 0 帧')
            elif enter and a<clear and b-clear<need and clear>first:
                issue = ('motion_join', f'入镜转场遮住了{name}的开头，转场后只剩 {b-clear} 帧')
            elif enter and length < need:
                issue = ('motion_short', f'{name}只持续 {length} 帧，约 {length/fps:.2f} 秒，建议至少 {need} 帧')
            elif enter and b > leave and not node.get('off'):
                left = max(0, tm['end_frame']-1-b-round(fps*scene.get('fade_out',0)))
                issue = ('motion_hold', f'{name}结束后离切镜或淡出只剩 {left} 帧')
            if not issue:
                continue
            code, msg = issue
            spec = node['motion']
            # Keep inactive phases and rotations coupled to their original timing.
            patch = {}
            text = ''
            cue = spec.get('cue')
            lineage = [node_at(scene,path[:j]) for j in range(1,len(path)+1)]
            simple = (enter and cue and not protected(scene, path) and
                      not any(k in node for k in ('spin','dx','dy','grow')) and
                      not any(k in p for p in lineage for k in ('at','off')) and
                      not any('motion' in p for p in lineage[:-1]) and
                      not any(motion._walk(node.get('children',[]))))
            if simple and code != 'motion_hidden':
                lo = max(first, fps*scene['cues'][cue[0]-1]['start'])
                hi = min(first+last, fps*scene['cues'][cue[1]-1]['end'])
                start, end = max(clear,math.ceil(lo)), min(leave,math.floor(hi))
                if end-start >= need:
                    span = max(need, min(length,end-start))
                    x = max(start, min(a, end-span))
                    y = x+span
                    patch = {'part':[(x-lo)/(hi-lo), (y-lo)/(hi-lo)]}
                    text = f'在原字幕段内将{name}移到第 {x} 至 {y} 帧'
            msg='图层 '+'.'.join(str(v+1) for v in path)+'　'+msg
            issues.append(dict(key=f"motion:{scene['number']}:"+'.'.join(map(str,path)),
                               code=code, severity='warn' if code!='motion_hold' else 'info',
                               shot=scene['number'], path=path, frame=min(first+last,max(first,(a+b)//2)),
                               message=msg, fix=text, patch=patch,
                               original_frames=[a,b], minimum=need))
    return issues


def repair(info, issues):
    for item in issues:
        if not item.get('fix'):
            continue
        scene = info['scenes'][item['shot']-1]
        node = node_at(scene,item['path'])
        node['motion'] = dict(node['motion'],**item['patch'])
        motion.bind(scene,scene['timing'],scene['cues'],info['fps'])
