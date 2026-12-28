#!/bin/sh
# No sudo, shell profile changes or global installs.
set -eu
cd "$(dirname "$0")"
root=$PWD
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) platform=macosx_11_0_arm64
    sub=4f/b6/53273f03693939d28b735d44d37dadd578187efefab8f91e1b3fdfb5dbfe
    sha=facb765f1064d5831935155ff350e181a691aeb57671edac3df03e4fc19c43ee ;;
  Darwin-x86_64) platform=macosx_10_12_x86_64
    sub=cc/44/25800c67dc2bfc113b878c51d46efb9de2db785315106197530caa393fdf
    sha=278b26679b8213678e50c675d44fe374086ae4451c10503021fba1745af1317f ;;
  Linux-x86_64) platform=manylinux2014_x86_64.manylinux_2_17_x86_64
    sub=82/2e/71128f4d8235d7d82560f0c9ab305f26880a2122e4402f464dff7aae14f1
    sha=db600d1278ae358b79cad74f956e1e147a9d234303dbf67c2749bb9f0446bb66 ;;
  Linux-aarch64|Linux-arm64) platform=manylinux2014_aarch64.manylinux_2_17_aarch64.musllinux_1_1_aarch64
    sub=c3/9c/539451da25a0501c0512317f41678d73a97601e29693ea0737a4b3967c24
    sha=8e0f49f43a6b8dffa1101e53543e751f8ef2b89e2554b820dfd556bc4a4ae3c3 ;;
  *) echo "暂不支持此平台。请参阅 INSTALL.md" >&2; exit 1 ;;
esac
for app in curl unzip; do
    command -v "$app" >/dev/null || { echo "需要系统工具 $app" >&2; exit 1; }
done
export UV_CACHE_DIR="$root/.runtime/cache" UV_PYTHON_INSTALL_DIR="$root/.runtime/python"
export UV_HTTP_TIMEOUT=150 UV_NO_PROGRESS=1 PYTHONUTF8=1 PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV
mkdir -p .runtime
whl=".runtime/uv-0.14.0-$platform.whl"
verify() {
    if command -v sha256sum >/dev/null; then got=$(sha256sum "$1")
    else got=$(shasum -a 256 "$1"); fi
    [ "${got%% *}" = "$sha" ]
}
echo "1/3  准备本地 Python 3.12"
if ! { [ -f "$whl" ] && verify "$whl"; }; then
    curl -q --proto '=https' --proto-redir '=https' -fLsS --connect-timeout 25 --max-time 240 --retry 2 \
        "https://files.pythonhosted.org/packages/$sub/uv-0.14.0-py3-none-$platform.whl" -o "$whl.part"
    verify "$whl.part" || { echo "uv 校验失败" >&2; exit 1; }
    mv -f "$whl.part" "$whl"
fi
unzip -p "$whl" '*/scripts/uv' > .runtime/uv.new
chmod 755 .runtime/uv.new
mv -f .runtime/uv.new .runtime/uv
if [ ! -x .venv/bin/python ]; then
    .runtime/uv --no-config venv --managed-python --python 3.12 --allow-existing .venv
fi
echo "2/3  安装当前目录的 Python 依赖"
.runtime/uv --no-config pip install --python .venv/bin/python -r requirements.txt
echo "3/3  核验字体、音视频工具和中文配音"
exec .venv/bin/python bootstrap.py "$@"
