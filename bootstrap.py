"""Check local prerequisites and install missing media tools under .runtime/."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

from runtime_env import activate, ROOT, BIN

FONT_SHA = "812a6fc1fe54b6d73a419245c32dfeba8aa33104d5be90d1cf6af082007cb71d"
RELEASES = {
    ("Darwin", "arm64"): ("macos/arm64/1795207104_9.1",
        "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
        "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd"),
    ("Darwin", "x86_64"): ("macos/amd64/1795212433_9.1",
        "35b3d82cccc2c1d644d49d15f5e57eb913a08ef68f798042c90eecec62c51f1e",
        "41ca7b7cba7992e33f1da3f1bf54db8ec103a4d387b1bfac3162062e8b1074ad"),
    ("Linux", "x86_64"): ("linux/amd64/1795205506_9.1",
        "707d4fa675932cc310e39e1506ac9224049786119689e345fed1c453a8a0896e",
        "5e4c53c9c86d6371027efa83d62c2cea00e02ded0234d8cc952d06c9259e4b33"),
    ("Linux", "aarch64"): ("linux/arm64/1795204341_9.1",
        "e42242dd20b01cf9fe6cff1902b6e5e72be07c2b551d95abc8f332cdb0ff7d86",
        "a1561aa2136bce9f51dac9b13be4480466a3031f82907d551619dcdc3b867ccc"),
}
WINDOWS = ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
           "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
           ("ffmpeg.exe", "ffprobe.exe"))


def packages(os_name, architecture):
    if os_name == "Windows" and architecture.lower() in ("amd64", "x86_64"):
        return [WINDOWS]
    if os_name == "Linux" and architecture == "arm64":
        architecture = "aarch64"
    key = (os_name, architecture)
    if key not in RELEASES:
        raise RuntimeError("此平台请自行安装带 libx264 和 ffprobe 的 FFmpeg")
    path, ffmpeg, ffprobe = RELEASES[key]
    return [(f"https://ffmpeg.martin-riedl.de/download/{path}/{name}.zip", sha, (name,))
            for name, sha in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe))]


def checksum(src, expected):
    with src.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest() if sys.version_info >= (3, 11) else hashlib.sha256(f.read()).hexdigest()
    if digest != expected:
        raise RuntimeError(f"{src.name} 校验不通过，请检查网络或重新解压原包")


def fetch(package, target):
    url, sha, names = package
    archive = target / (names[0] + ".zip")
    subprocess.run(["curl.exe" if os.name == "nt" else "curl", "-q", "--proto", "=https",
                    "--proto-redir", "=https", "-fsSL", "--retry", "2", "--connect-timeout", "25",
                    "--max-time", "300", "-o", str(archive), url], check=True)
    checksum(archive, sha)
    with zipfile.ZipFile(archive) as z:
        for name in names:
            members = [m for m in z.infolist() if not m.is_dir() and Path(m.filename).name == name]
            if len(members) != 1:
                raise RuntimeError(f"压缩包未找到唯一的 {name}")
            with z.open(members[0]) as src, (target / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
            (target / name).chmod(0o755)


def tools(directory=None):
    def binary(name):
        if directory:
            return str(directory / (name + (".exe" if os.name == "nt" else "")))
        exe = shutil.which(name)
        if not exe:
            raise RuntimeError(f"缺少 {name}")
        return exe
    ffmpeg, ffprobe = binary("ffmpeg"), binary("ffprobe")
    with tempfile.TemporaryDirectory(dir=ROOT / ".runtime") as td:
        sample = str(Path(td) / "check.mp4")
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=black:s=32x32:d=0.2", "-f", "lavfi", "-i",
                        "sine=frequency=600:duration=0.2", "-c:v", "libx264", "-c:a", "aac", sample],
                       check=True, timeout=35)
        probe = subprocess.check_output([ffprobe, "-v", "error", "-show_streams", "-of", "json", sample], timeout=35)
        if [s["codec_name"] for s in json.loads(probe)["streams"]] != ["h264", "aac"]:
            raise RuntimeError("H.264 / AAC 编码验证失败")
    return ffmpeg, ffprobe


def media(install):
    activate()
    try:
        return tools()
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError):
        if not install:
            raise
    print("下载 FFmpeg 和 ffprobe 9.1 并校验", flush=True)
    archives = packages(platform.system(), platform.machine())
    BIN.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=BIN.parent) as td:
        folder = Path(td)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda pkg: fetch(pkg, folder), archives))
        for exe in tools(folder):
            Path(exe).replace(BIN / Path(exe).name)
    activate()
    return tools()


def main():
    cli = argparse.ArgumentParser(description="准备 YouliaoCut 所需的媒体程序、字体与配音")
    cli.add_argument("--check", action="store_true", help="仅进行离线检查")
    args = cli.parse_args()
    try:
        from PIL import ImageFont
        font = ROOT / "assets/ZCOOLKuaiLe-Regular.ttf"
        checksum(font, FONT_SHA)
        ImageFont.truetype(str(font), 32).getmask("你好")
        BIN.parent.mkdir(exist_ok=True)
        print("通过编码与探测验证", *media(not args.check), flush=True)
        # Independent downloads. Both paths also support a strictly offline check.
        legacy=[sys.executable,str(ROOT/'tts_local.py'),'--check' if args.check else '--install']
        current=[sys.executable,str(ROOT/'voice_model.py')]+(['--check'] if args.check else [])
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(subprocess.run,cmd,check=True) for cmd in (legacy,current)]
            for job in jobs:job.result()
        if not args.check:
            (BIN.parent / "ready").write_text("0.11.0\n", encoding="utf-8")
        print("YouliaoCut 已就绪。用 youliao.cmd --help 查看入口。" if os.name == "nt"
              else "YouliaoCut 已就绪。用 sh youliao --help 查看入口。")
    except (OSError, RuntimeError, ImportError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        cli.exit(1, f"环境检查没有通过，请参阅 INSTALL.md。{e}\n")


if __name__ == "__main__":
    main()
