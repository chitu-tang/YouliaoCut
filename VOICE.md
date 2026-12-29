# 普通话旁白

## 可选的豆包语音 3.0

主包通过火山引擎[官方接口](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh)使用预置音色，不包含云端模型或密钥。仅在选用 `--mode doubao` 并按提示确认新合成时发送待合成文字、参数和鉴权信息。授权、计费及 AI 内容标识按相应服务条款和实际用途核对。负责剪辑的助手不需要拿到密钥。[开通、试音、费用和错误码](DOUBAO.md)

## 新片的本地普通话

本地启用 dubbing 时使用 [Kokoro v1.1 中文模型](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) 的 [sherpa-onnx int8 模型包](https://k2-fsa.github.io/sherpa/onnx/tts/all/Chinese-English/kokoro-multi-lang-v1_1.html)。模型随附 Apache-2.0 许可，见实际下载的 LICENSE 和 README。项目代码许可不替代模型与第三方数据许可。合成声音不涉及用户声音样本。请勿冒充他人。

安装器下载约 147 MB 的[固定模型包](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-multi-lang-v1_1.tar.bz2)。归档 SHA-256 为 `6ea79a9e7384721688b715d0fd4075a057559ca98e82b17760ead993918c777c`。下载中断可重试。如需离线准备该模型，把校验正确的归档放在 `.runtime/kokoro-int8-multi-lang-v1_1.tar.bz2.part`，注意末尾的 .part。重跑安装器时会复核、提取所需的七个文件并试音。Python、媒体工具和旧配音需要分别就绪。

本包实现读音转换、按语意分句、语气处理、重读和发音时间映射。直接用 ONNX Runtime 在 CPU 上运算。正式合成不会临时联网，缺少模型或计时不合法时停止。用项目 Python 执行 `python voice_model.py --check` 可单独离线试音。音色编号 3 到 102，未逐个验证自然度。没有真人录音能保证的情感与发音，需试听。参见 [DUBBING.md](DUBBING.md)。

## 旧工程与 --dub off

新装用户可先运行随包的安装程序。安装器会在项目隔离环境内准备 Piper，并运行 `python tts_local.py --install`。首次安装需要联网获取公开依赖和语音模型。下载内容不包括你的稿件、音频或任何声音样本。离线合成只需本机 CPU。

### 旧配音如何选择

| 剪辑参数 | 行为 |
| --- | --- |
| `--mode auto` | 优先使用工程里提供的原声。没有原声时先用 Piper 普通话。如本机无法启动 Piper，macOS 可退回到系统朗读并提示。已用 Piper 生成的镜头之后若出错会停下，避免同一条片中途换嗓音。 |
| `--mode local` | 所有分镜都用本地 Piper 合成。没有模型或引擎出错时停止。三平台通用的配音入口。 |
| `--mode say --voice Tingting` | 使用 macOS 系统语音。需要该语音已安装且当前环境允许朗读。auto 下指定 `--voice` 也会为未提供原声的段落选择系统朗读。 |
| `--mode silent` | 主动选择无声预览，按文本估计时长，也关闭音效。 |

合成时不下载权重，不调用在线语音服务。Piper 作为独立命令运行，台词通过标准输入传递，进程设置 `ORT_DISABLE_TELEMETRY=1`。两项噪声参数设为零，以降低预览和正式渲染时的差异。语音合成失败不会默默输出无声片。工程含自有录音时请选择 auto，强制朗读会忽略原音。

普通话旁白建议每段约 20 到 40 个字。日期、百分比、公式可先写成读法，画面标题使用数字。多音字、专有名词和长句要复听。最终的 `timeline.json` 会列出每段使用的音源，`narration.wav` 保留拼好的干声。

### Piper 试音与离线准备

以下命令在项目目录下运行，python 指向项目的 .venv 解释器。无系统音色时可以直接验证 local 模式。试音会合成短句并检查波形，不会改变系统音量。

```sh
python tts_local.py --check
python cut.py examples/hello.txt -o voice-test --mode local --preview
```

如果无法访问 Hugging Face，可在能联网的电脑下载下列两个文件，原名放进项目的 `.runtime/voice/`，再运行试音命令。权重校验失败时请重新下载并检查代理，勿跳过校验。首次安装以外的渲染不会自动下载模型。

| 文件 | SHA-256 |
| --- | --- |
| [zh_CN-huayan-medium.onnx](https://huggingface.co/rhasspy/piper-voices/resolve/6992629d6fdfcf57cbf19cae34e747a532a390f6/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx) | `9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d` |
| [zh_CN-huayan-medium.onnx.json](https://huggingface.co/rhasspy/piper-voices/resolve/6992629d6fdfcf57cbf19cae34e747a532a390f6/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json) | `d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b` |

音色共约 63.2 MB。另需下载引擎和推理依赖。[Piper 1.9.2](https://pypi.org/project/piper-tts/1.9.2/#files) 发布了适合常见 Mac、Windows x64、Linux x64 和 Linux ARM64 的 Python 安装包。不同系统还受 ONNX Runtime 和媒体工具可用性影响。这版普通话通路已在 macOS Apple Silicon 和 Python 3.12 下实测，其他平台需真机复核。

## 许可与使用边界

本项目的 MIT 许可只覆盖自有代码和文档。公开源码包不含 Piper 可执行文件、语音模型或训练素材。[Piper 引擎](https://pypi.org/project/piper-tts/1.9.2/) 标注 GPL-3.0-or-later。[语音仓库](https://huggingface.co/rhasspy/piper-voices) 标注 MIT，[Huayan 模型卡](https://huggingface.co/rhasspy/piper-voices/blob/6992629d6fdfcf57cbf19cae34e747a532a390f6/zh/zh_CN/huayan/medium/MODEL_CARD) 把训练数据集许可标注为 Unknown。公开音色不等于已取得特定商业用途的全部权利。再分发第三方组件或商用前请单独核对相关条款，也可使用有权使用的自备录音。系统音色按对应平台条款使用。
