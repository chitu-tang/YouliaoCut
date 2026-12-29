"""Offline shot log. Rendered cuts are reviewed from decoded final frames."""
from collections import Counter
from html import escape
import json
from pathlib import Path

from mix import cue_frame
import media_library
import transitions


def save(folder,name,obj):
    (folder/name).write_text(json.dumps(obj, ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def write(folder,report,info,preview):
    folder = Path(folder)
    media = folder/'build'
    images = folder/'frames'
    images.mkdir()
    fps = info['fps']
    cuts,credits,counts = [],{},Counter()
    for s,row in zip(info['scenes'],report['shots']):
        tm = s['timing']
        parts = s.get('clips') or [dict(first=tm['start_frame'],last=tm['end_frame'],kind='drawing')]
        row['clips'] = parts
        for j,clip in enumerate(parts,1):
            start,stop = clip['first'],clip['last']
            start += s.get('transition_frames',0) if j==1 else 0
            if j==len(parts):
                stop -= round(s.get('fade_out',0)*fps)
            stop = max(start+1,stop)
            ids = [start+round((stop-start-1)*f) for f in (.09,.50,.91)]
            cuts.append((s,row,j,clip,ids))
            counts[clip['kind']] += 1
            if 'sha256' in clip:
                credits.setdefault(clip['sha256'],clip)
    # For previews use the same frame stream as the encoder (without incoming blends).
    if preview:
        import cut
        for s,row,j,c,ids in cuts:
            for k,f in enumerate(ids,1):
                if s.get('clips'):
                    import mix
                    it = mix.sequence(s,folder,fps,f-s['timing']['start_frame'])
                else:
                    it = cut.frames(s,s['timing'],s['cues'],fps,folder,{},True)
                try:
                    im=next(it)
                    im.resize((480,270)).save(images/f"{row['shot']:02}-{j}-{k}.jpg",quality=91)
                finally:
                    it.close()
    else:
        for first in range(0,len(cuts),24):
            batch = cuts[first:first+24]
            frames = transitions._decode(media/'film.mp4',sorted({f for *_,ids in batch for f in ids}))
            for _,row,j,_,ids in batch:
                for k,f in enumerate(ids,1):
                    frames[f].save(images/f"{row['shot']:02}-{j}-{k}.jpg",quality=92)
    summary = dict(cuts=len(cuts),kinds=dict(counts),unique=len(credits),
                   requests=len(report['tasks']),excluded=len(report['rejected']),
                   material_shots=sum(bool(r['selected']) for r in report['shots']))
    save(folder,'materials.json',dict(report,summary=summary,preview=preview))
    save(folder,'生成任务.json',dict(tasks=report['tasks']))
    lines = [info['title'],'', '以下素材经剪辑、缩放或裁切并配有旁白和字幕。未使用源音轨。','']
    for c in credits.values():
        if any(item.get('sha256')==c['sha256'] and item.get('look')=='moonlight' for _,_,_,item,_ in cuts):
            lines.append('本片对以下素材做了夜色调色。')
        lines.extend([c.get('original_title',c['title']),c['author'],c['source']])
        for key in ('original_source','credit','attribution','changes','license','license_url'):
            if c.get(key):
                lines.append(c[key])
        lines.append('')
    (folder/'素材署名.txt').write_text('\n'.join(lines),encoding='utf-8')
    rows = []
    labels = dict(media_library.LABELS,drawing='分镜原画面')
    for s,row,j,c,ids in cuts:
        i = row['shot']
        times = f"{c['first']/fps:.2f} – {c['last']/fps:.2f} s"
        gallery = ''.join(f'<img loading="lazy" src="frames/{i:02}-{j}-{k}.jpg" alt="镜头 {i} 取样 {k}">' for k in (1,2,3))
        desc = row['parts'][j-1]
        why = desc['reason']
        if s.get('clips'):
            hits = desc['candidates'][0]['hits']
            why += '　'+('命中 '+'、'.join(hits) if hits else ('本机图文选镜' if 'vision' in report else '指定素材'))
            why += '　'+c['author']+' · '+c['license']
        else:
            why = ' / '.join(dict.fromkeys(x['reason'] for x in row['parts']))
        conflicts = [r for part in ([desc] if s.get('clips') else row['parts']) for r in part['conflicts']]
        if conflicts:
            why += '　排除 '+'，'.join(x['name']+'（'+x['reason']+'）' for x in conflicts[:2])
        warnings = '　'.join(c.get('warnings',[]))
        spoken = '，'.join(cc['text'] for cc in s['cues'] if
                         c['first'] <= cue_frame(cc['start'],fps) < c['last'])
        title = c.get('title') or ' / '.join(p['query'] for p in row['parts'])
        rows.append(f'''<article data-kind="{c['kind']}">
        <header><b>{i:02}.{j}　{labels[c['kind']]}</b><button data-time="{c['first']/fps:.5f}">{times}</button></header>
        <h2>{escape(spoken or s['text'])}</h2><div class="strip">{gallery}</div>
        <p>{escape(title)}</p><small>{escape(why)}</small>
        <strong>{escape(warnings)}</strong></article>''')
    buttons = ''.join(f'<button data-filter="{k}">{labels[k]} · {v}</button>' for k,v in counts.items())
    player = ('<p>预览图不含完整转场。分镜原画面仅示意代表帧。</p>' if preview else
              '<video id="player" controls preload="metadata" src="build/film.mp4"></video>')
    template = Path(__file__).with_name('mix_desk.html').read_text(encoding='utf-8')
    from string import Template
    html = Template(template).substitute(title=escape(info['title']),player=player,buttons=buttons,
                                          total=len(cuts),sections=''.join(rows))
    (folder/'素材导演台.html').write_text(html,encoding='utf-8')
    print('素材导演台    '+'    '.join(f'{labels[k]} {v} 段' for k,v in counts.items()))
    return summary
