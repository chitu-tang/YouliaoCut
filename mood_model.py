"""Optional offline speech-expression cue. Only install() downloads weights.

The model classifies short speech windows. Neither its softmax nor a neutral
label measures naturalness, sincerity, a person's feelings, or TTS origin.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

NAME = 'emotion2vec+ base · ONNX INT8'
REPO = 'yj000018/eya-emotion2vec-onnx'
REVISION = '570348794bec1425e3cf3829716244d750f43e0a'
FILE = 'e2v_base.int8-web.onnx'
SIZE = 119128801
SHA256 = 'dd0e2e58e50c035487f6ad618f0aec424a30a5243c64d12c8fd49dadae77a6cd'
URL = f'https://huggingface.co/{REPO}/resolve/{REVISION}/{FILE}'
DIRECTORY = Path(__file__).resolve().parent / '.runtime' / 'mood'
# Order from the pinned e2v_labels.json. Use the same Chinese names in reports.
LABELS = ('愤怒', '厌恶', '恐惧', '开心', '中性', '其他', '悲伤', '惊讶', '未知')
RATE = 24000
WINDOW = RATE * 4


def _valid(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != SIZE:
        return False
    digest = hashlib.sha256()
    with path.open('rb') as fp:
        for block in iter(lambda: fp.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest() == SHA256


def installed():
    return (not DIRECTORY.parent.is_symlink() and not DIRECTORY.is_symlink()
            and _valid(DIRECTORY / FILE))


def install():
    _fetch()
    model = Model()
    # Validate the CPU execution path with a quiet test tone, never a user clip.
    # Only check the output contract. A tone has no meaningful emotion label.
    t = np.arange(RATE, dtype=np.float64) / RATE
    probe = model.predict(np.rint(1500 * np.sin(2*np.pi*330*t)).astype(np.int16))
    if not probe['windows']:
        raise RuntimeError('情绪模型试算没有返回结果')
    print(f'{NAME} 校验和本机试算通过。仅供复听参考。', flush=True)


def _fetch():
    """HTTPS public weights only. Atomic replacement after a pinned checksum."""
    if DIRECTORY.is_symlink() or DIRECTORY.parent.is_symlink():
        raise RuntimeError('情绪模型只能安装在主包内的普通目录')
    target = DIRECTORY / FILE
    if installed():
        return
    if target.is_symlink():
        raise RuntimeError('请检查情绪模型文件，不能使用符号链接')
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    print(f'从 Hugging Face 下载 {NAME}，约 {SIZE/1e6:.1f} MB。模型许可见 MOOD_MODEL.md。', flush=True)
    with tempfile.TemporaryDirectory(dir=DIRECTORY) as tmp:
        part = Path(tmp) / FILE
        cmd = ['curl.exe' if os.name == 'nt' else 'curl', '-q', '--proto', '=https',
               '--proto-redir', '=https', '-fsSL', '--retry', '2', '--connect-timeout', '25',
               '--max-time', '600', '--max-filesize', str(SIZE), '-o', str(part), URL]
        allowed = {'SYSTEMROOT', 'WINDIR', 'PATH', 'TMP', 'TEMP', 'TMPDIR', 'HTTPS_PROXY',
                   'NO_PROXY', 'CURL_CA_BUNDLE', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}
        env = {k:v for k,v in os.environ.items() if k.upper() in allowed}
        try:
            subprocess.run(cmd, check=True, env=env)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError('未能下载情绪模型，请检查网络与本机 curl 后重试') from exc
        if not _valid(part):
            raise RuntimeError('情绪模型未通过 SHA-256 校验，未采用下载的文件')
        part.replace(target)


@lru_cache(maxsize=1)
def _load(path):
    import onnxruntime as rt
    if hasattr(rt, 'disable_telemetry_events'):
        rt.disable_telemetry_events()
    opt = rt.SessionOptions()
    opt.intra_op_num_threads = min(4, os.cpu_count() or 1)
    opt.inter_op_num_threads = 1
    opt.add_session_config_entry('session.intra_op.allow_spinning', '0')
    try:
        session = rt.InferenceSession(str(path), opt, providers=['CPUExecutionProvider'])
    except Exception as exc:
        raise RuntimeError('本机无法加载情绪模型，请检查 ONNX Runtime 与可用内存') from exc
    inputs = [(x.name, x.shape, x.type) for x in session.get_inputs()]
    outputs = [(x.name, x.shape, x.type) for x in session.get_outputs()]
    if inputs != [('wav', [1, 64000], 'tensor(float)')] or outputs != [('probs', [1, 9], 'tensor(float)')]:
        raise RuntimeError('情绪模型输入输出与预期不符')
    return session


def _resample(block):
    """24 kHz PCM16 -> 16 kHz float, anti-alias at 48 kHz, zero phase."""
    # Upsample by two, low-pass below 8 kHz, decimate by three.
    up = np.zeros(2 * len(block), dtype=np.float32)
    up[::2] = block.astype(np.float32) / 32768
    taps = np.sinc(np.arange(-63, 64) * (7500 / 24000)) * np.kaiser(127, 8)
    taps *= 2 / taps.sum()
    samples = np.convolve(up, taps.astype(np.float32), mode='same')[::3]
    x = np.zeros((1, 64000), dtype=np.float32)
    x[0, :len(samples)] = np.clip(samples, -1, 1)
    return x


def _starts(count):
    if count <= WINDOW:
        return (0,)
    # Even coverage of the full utterance, never more than a 4 s step.
    n = (count + WINDOW - 1) // WINDOW
    return tuple(round(i * (count - WINDOW) / (n - 1)) for i in range(n))


class Model:
    name = NAME
    revision = REVISION

    def __init__(self):
        if not installed():
            raise RuntimeError('缺少或无法验证本机情绪模型，请先显式安装，见 MOOD_MODEL.md')
        self._session = _load(DIRECTORY / FILE)

    def predict(self, pcm):
        """24 kHz mono int16, one utterance. Equal votes across usable windows."""
        pcm = np.asarray(pcm)
        if pcm.ndim != 1 or pcm.dtype != np.dtype('int16') or len(pcm) > 180 * RATE:
            raise ValueError('情绪分析需要 24 kHz 单声道 int16 录音，每段不超过 180 秒')
        windows, predictions = [], []
        for i in _starts(len(pcm)):
            block = pcm[i:i + WINDOW]
            if len(block) < RATE // 2:
                continue
            # A zero waveform can produce a confident label. Skip silence,
            # near-DC and sparse clicks rather than calling that an emotion.
            frames = block[:len(block)//240*240].reshape(-1, 240)
            if np.count_nonzero(np.std(frames, axis=1) > 32) < 20:
                continue
            wav = _resample(block)
            try:
                raw = self._session.run(['probs'], {'wav': wav})[0]
            except Exception as exc:
                raise RuntimeError('本机情绪分析失败，请检查模型和输入音频') from exc
            probs = np.asarray(raw, dtype=np.float64)
            if (probs.shape != (1, len(LABELS)) or not np.isfinite(probs).all()
                    or (probs < 0).any() or (probs > 1).any() or abs(probs.sum() - 1) > 1e-4):
                raise RuntimeError('情绪模型返回了无效的分类分数')
            vec = probs[0]
            predictions.append(vec)
            windows.append(dict(start=round(i/RATE, 4), end=round((i+len(block))/RATE, 4),
                                label=LABELS[int(vec.argmax())], confidence=float(vec.max())))
        if not predictions:
            return dict(model=NAME, label='未知', confidence=0., scores=dict.fromkeys(LABELS, 0.),
                        consistent=False, windows=[], reason='语音过短或有效信号不足')
        avg = np.mean(predictions, axis=0)
        label = LABELS[int(avg.argmax())]
        return dict(model=NAME, label=label, confidence=float(avg.max()),
                    scores=dict(zip(LABELS, avg.tolist())), windows=windows,
                    consistent=all(x['label'] == label for x in windows))
