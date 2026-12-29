# 第一次安装

解压到自己能写入的普通文件夹。确认压缩包来源可信后，在这里打开终端。使用启动器时，缺少环境会自动安装，也可以单独准备环境。

| 系统 | 先装环境 | 查看命令 | 离线检查 |
| --- | --- | --- | --- |
| macOS、Linux | `sh install.sh` | `sh youliao --help` | `.venv/bin/python bootstrap.py --check` |
| Windows x64 | `.\install.cmd` | `.\youliao.cmd --help` | `.\.venv\Scripts\python.exe bootstrap.py --check` |

macOS 可双击 `install.command`。如果解压工具没有保留执行权限，使用表中的 sh 命令。安装会在本目录内创建 `.runtime` 和 `.venv`，不用管理员权限，不改系统的 Python 或启动文件。装好后，按[使用说明](README.md)选择编导入口。包内的 [SKILL.md](SKILL.md) 可由已有的 AI 助手直接读取，不需要额外安装个人技能。

## 需要准备什么

- 首次安装需要联网下载，预留约 2 GB 可用空间给运行环境，成片和工程另计。下载中断时可重跑安装命令。用新目录测试时应重新解压原包，虚拟环境内部含有本机路径。
- macOS 支持 Apple 芯片和 Intel 的安装脚本。Linux 面向使用 glibc 的 x86-64 和 ARM64 发行版，需要 sh、curl、unzip、sha256sum 或 shasum。Windows 面向 x64 Windows 10/11，需系统可用的 curl.exe、certutil.exe、findstr.exe、tar.exe。还需要各依赖为您的操作系统版本提供二进制包。
- 已在 Apple 芯片 Mac 上用全新目录和系统默认命令路径测试。Windows 和 Linux 的真机结果仍待验证。
- 安装器提供剪辑和配音所需的环境。使用外部 AI 助手或本地语言模型时，仍需相应的应用或服务。用户主题、工程和素材不会被安装器提交给软件源。

## 安装时会发生什么

1. 从 [PyPI 的 uv](https://pypi.org/project/uv/0.14.0/#files) 下载固定版本的 wheel，核对 SHA-256，只提取 uv。它负责[下载受管理的 Python 3.12](https://docs.astral.sh/uv/guides/install-python/) 以及从包源安装 [requirements.txt](requirements.txt) 里的依赖。默认配置需访问 PyPI、files.pythonhosted.org 和 GitHub Release 下载服务。
2. 核对随包字体的 SHA-256 并实际绘字。调用已安装的 ffmpeg 编码 H.264 和 AAC 测试片，再用 ffprobe 探测。缺少工具或编码能力时，下载 9.1 版媒体程序。macOS 和 Linux 使用 [Martin Riedl 的构建](https://ffmpeg.martin-riedl.de/)，Windows 使用 [Gyan 的 essentials 构建](https://github.com/GyanD/codexffmpeg/releases/tag/9.1)。安装器核对压缩包 SHA-256，仅取需要的两个可执行文件，测试通过后放进 `.runtime/bin`。
3. 同时运行 `voice_model.py`，安装 Kokoro 普通话模型和词典（约 147 MB 下载量），验证出声和发音时长。运行 `tts_local.py --install`，下载并校验 [Huayan 普通话模型](https://huggingface.co/rhasspy/piper-voices/tree/6992629d6fdfcf57cbf19cae34e747a532a390f6/zh/zh_CN/huayan/medium)，用本机合成一句测试语音并检查音频。试音成功后写入 `.runtime/ready`。详见 [VOICE.md](VOICE.md)。

从旧版升级建议重新解压到新目录并安装。若直接更新了已有代码，请重新运行安装脚本以补齐模型。

## 遇到错误

- 网络超时或文件校验失败时，保留报错，确认下载站点可达后重试。不要关闭校验。已有兼容的 FFmpeg 和 ffprobe 时可让两者出现在当前终端的 PATH，再重试。
- 不能直接移动已安装的目录。换电脑或路径时，重新解压原包并安装，再复制自己的工程和素材。不要随工程分享本机运行环境。
- 离线检查会创建并清理本地测试片与试音，不会下载软件。若提示缺少依赖或模型，联网后重跑安装命令。
