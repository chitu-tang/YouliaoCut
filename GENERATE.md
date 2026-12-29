# 给缺画面的镜头补一张图或一段视频

如果刚装好 YouliaoCut，可以直接跳过这一步。普通混剪会保留能画出来的分镜，找不到必需素材时会提示你补齐。安装包不含 ComfyUI 和生图、生视频模型，也不会自动下载或调用它们。

本页适合已经能在自己电脑上用 ComfyUI 离线出图或出视频的人。一次只生成一件候选素材，默认先检查文件，等你选好任务并确认后再提交。

## 先看哪一镜缺画面

可以把这段话发给打开项目的助手。

> 用随包 Skill 检查我的 story.json 和“我的素材”目录，列出缺画面的镜号、字幕号和提示词，另存生成任务.json。先不要生成，也别改我的原分镜。

自己操作时，在安装好的项目文件夹执行下列命令。已有同名任务单时换一个新文件名。没有素材目录就去掉 `--media 我的素材`。

```sh
sh youliao --check --mix --plan story.json --media 我的素材 --tasks 生成任务.json
```

Windows 把 `sh youliao` 换成 `.\youliao.cmd`，把下文的 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`。

任务单里 `shot` 是镜号，`cue` 是这一镜内从第几条字幕开始，均从 1 起算。核看 `prompt` 里的画面描述，删掉隐私和无关信息。看清任务需要 `ai_image` 插画还是 `ai_video` 视频。实拍证据、操作界面请用真实来源。

## 准备一个你信任的本地工作流

1. 在 ComfyUI 里用本机已有模型验证能离线生成一张静图或一段视频。选择与任务相同的类型。先检查模型许可、提示词和输出尺寸，批量设为 1。
2. 在工作流副本中，找到连到采样器正向输入的 `CLIPTextEncode`。在它的文字框里写一次 `{{PROMPT}}`。可以保留前后的风格描述。负向提示词保持原样。
3. 只保留一个保存节点。静图用 `SaveImage`，视频用 `CreateVideo` 接 `SaveVideo`，也可以用 `SaveWEBM`。从 ComfyUI 导出 **API 格式** 的 JSON，保存为 `workflow.json`。普通画布文件无法直接提交。

支持常见的内置 KSampler 文生图和文生视频流程。可用 `CheckpointLoaderSimple`，或分别加载 UNET、CLIP 和 VAE。模型名须为对应模型目录下的单个 `.safetensors` 文件名。可用的空白输入包括 `EmptyLatentImage`、`EmptySD3LatentImage` 和 `EmptyHunyuanLatentVideo`。完整节点和参数见 [generate_media.py](generate_media.py) 的 `_FIELDS`。不接收自定义节点、脚本、附件读取、云端付费节点、密钥字段或额外的输出节点。

## 先检查，再决定是否提交

以下示例用第 3 镜的第 1 条字幕。请改成任务单里的实际编号。

```sh
.venv/bin/python generate_media.py 生成任务.json workflow.json --shot 3 --cue 1
```

这一步只读两个本地文件，检查结构、节点和正负向连接。它无法判断本机是否已安装对应节点或模型。请核实 **本机服务也可信且能断网工作**。即使连接地址在本机，服务、扩展或工作流自身仍可能联网、传出内容或产生费用。这里仅供本地离线使用。

确认后执行下面一条。程序将包含选中提示词的工作流发至 `127.0.0.1:8188`。若你已确认另一端口属于本机离线 ComfyUI，可加 `--port 端口号`。它不会通过代理访问外站，也不会跟随重定向。

```sh
.venv/bin/python generate_media.py 生成任务.json workflow.json --shot 3 --cue 1 --out 我的素材 --confirm-local
```

记下终端打印的任务编号。程序只提交一次，最长轮询 30 分钟。超时或断开时，**先在 ComfyUI 的队列和历史中查该任务**，服务可能还在运行。不要立即重复提交。生成文件可能带有提示词和工作流信息，公开分享前检查元数据。

## 检查并放回分镜

1. 打开“我的素材”中新增的图片或视频。视频从头看到尾，尤其看关节、重心、接触位置和前后帧是否自然。核对是否确实呈现了任务中描述的动作。错图、变形、黑帧或权利不明的素材，保持未确认。
2. 打开同名说明，例如 `ai_003_01_….png.json`。按实际情况填写 `author` 和 `license`，补全模型、来源及需要的署名，修正不准确的 `tags`。核实画面和使用许可后，将 `"reviewed": false` 改为 `"reviewed": true`。保留 `sha256`。许可仍写“待确认”时，素材会继续被跳过。
3. 在 **分镜副本** 里把对应 `material` 的 `prefer` 设为 `ai_image` 或 `ai_video`。要选定这件素材，可把说明里 `sha256` 的前 12 位填入 `id`。保留正确的 `cue`。AI 生成的画面只用于示意，不能充当实拍证据。不要移除说明文件，也不要把生成素材申报为本人实拍。
4. 先检查选择结果，再导出。以下用 `story-mix.json` 作为修改后的分镜名。

```sh
sh youliao --check --plan story-mix.json --media 我的素材
sh youliao --quick --plan story-mix.json --media 我的素材
```

开发者可以参考 [ComfyUI 的本机接口说明](https://docs.comfy.org/development/comfyui-server/comms_routes) 和 [官方 API 示例](https://github.com/Comfy-Org/ComfyUI/blob/master/script_examples/websockets_api_example.py)。随包测试模拟了提交、轮询和回收，并对返回的图片和视频运行本地解码。实际模型的兼容性及画质需要在你的工作流上验证。
