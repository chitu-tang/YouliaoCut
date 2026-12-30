"""Write the offline review page with links to checked, local recordings."""
from array import array
import json
from pathlib import Path
import sys
from urllib.parse import quote
import wave


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)


def _inline(value):
    return _json(value).replace('<', r'\u003c')


def _local(folder, name):
    """Only expose actual episode files. Encode URL delimiters and percent signs."""
    if not isinstance(name, str) or not name or any(ord(c) < 32 for c in name):
        return None
    parts = name.replace('\\', '/').split('/')
    if any(p in ('', '.', '..') or ':' in p for p in parts):
        return None
    path = folder.joinpath(*parts)
    try:
        if path.is_file() and path.resolve().is_relative_to(folder):
            return path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _track(folder, name):
    path = _local(folder, name)
    if not path or path.suffix.lower() != '.wav':
        return None
    try:
        with wave.open(str(path), 'rb') as w:
            n, rate = w.getnframes(), w.getframerate()
            if (w.getnchannels() != 1 or w.getsampwidth() != 2 or not n or
                    not 8000 <= rate <= 96000 or n > 600*rate):
                return None
            count = min(160, n)
            peaks = []
            for i in range(count):
                length = (i+1)*n//count - i*n//count
                samples = array('h', w.readframes(length))
                if len(samples) != length:
                    return None
                if sys.byteorder != 'little':
                    samples.byteswap()
                peaks.append(max(max(samples), -min(samples)))
    except (OSError, EOFError, ValueError, wave.Error):
        return None
    return dict(src=quote(path.relative_to(folder).as_posix()), seconds=n/rate, peaks=peaks)


def _display(report):
    """Keep request IDs, raw model output and proof details in the audit file only."""
    data = {k: report[k] for k in ('title', 'engine', 'preview') if k in report}
    data['shots'] = []
    names = ('shot', 'text', 'emotion', 'instruction', 'before', 'after', 'candidate',
             'actions', 'decision', 'result', 'start', 'end', 'source', 'candidate_source',
             'removed_ms')
    for row in report['shots']:
        visible = {k: row[k] for k in names if k in row}
        for key in ('mood', 'candidate_mood', 'final_mood'):
            if row.get(key):
                visible[key] = {k: row[key][k] for k in ('label', 'confidence') if k in row[key]}
        for key in ('findings', 'remaining', 'candidate_findings'):
            if key == 'candidate_findings':
                if not row.get('candidate_review'):
                    continue
                notes = row['candidate_review'].get('findings', [])
            else:
                notes = row.get(key, [])
            visible[key] = [{k: f[k] for k in ('code', 'reason', 'excerpt', 'start', 'end', 'level')
                             if k in f} for f in notes]
        data['shots'].append(visible)
    return data


def write(folder, report):
    """Preserve the producer's audit record, plus local-only playback metadata."""
    folder = Path(folder).resolve()
    data = _json(report)
    media = {
        'film': not report.get('preview') and bool(_local(folder, 'build/film.mp4')),
        'tracks': [{k: _track(folder, row.get(k)) for k in ('before', 'candidate', 'after')}
                   for row in report['shots']],
    }
    links = [('审听记录.json', '审听记录')]
    for name, label in [('复听台.html', '复听台'), ('配音凭证.json', '配音凭证')]:
        if _local(folder, name):
            links.append((name, label))
    nav = ''.join(f'<a href="{path}">{label}</a>' for path, label in links)
    template = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
    # Only the last substitution includes arbitrary user text.
    page = template.replace('__NAV__', nav).replace('__MEDIA__', _inline(media))
    page = page.replace('__REPORT__', _inline(_display(report)))
    (folder/'审听记录.json').write_text(data+'\n', encoding='utf-8')
    (folder/'审听台.html').write_text(page, encoding='utf-8')
