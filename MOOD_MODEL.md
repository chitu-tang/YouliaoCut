# 让电脑先听一遍语气

可选的 emotion2vec+ base 会听配音片段，给出大致的语气分类。它能帮助找到值得复听的位置。它无法判断配音是否出自真人，也听不出「试探着问」「歉意转期待」这样的细微表演。没有安装时仍可使用 `--listen` 检查节奏、停顿和重音。

## 怎么用

把主包交给能在本机运行程序的助手，说一句话就可以开始。

> 给这份 YouliaoCut 安装本机情绪模型，用免费本机声音做随包的《月亮》，检查语气和断句，让我在审听台对比修改前后。

第一次安装需要联网。情绪分析会下载约 119 MB 的公开模型，主包及其他依赖的体积另计。这一步不需要账号或密钥。下载通过校验后，在本机用测试音做一次试算。录音、剧本和审听结果不会发给模型仓库。选择豆包配音时，云端合成另按[豆包使用说明](DOUBAO.md)核对要发送的内容与费用。

希望自行运行时，进入解压后的主包目录，Mac 或 Linux 执行

```sh
sh youliao --install-mood
sh youliao --quick --plan examples/moon-emotion.json --mode local --mood --no-library
```

Windows PowerShell 执行

```powershell
.\youliao.cmd --install-mood
.\youliao.cmd --quick --plan examples/moon-emotion.json --mode local --mood --no-library
```

上面的试跑只用分镜自带的备用画面。已有选镜或配音命令时，在原命令末尾增加 `--mood` 即可。它同时开启情绪导演与审听。模型安装在这个主包的 `.runtime/mood` 目录。缺少模型或文件损坏时，请单独重跑安装命令。若不需要情绪分类，将 `--mood` 换成 `--listen`。

## 怎么看结果

打开新工程里的「审听台.html」，先听原配，再听定稿。语气与导演意图有偏差时，程序可能提示复听。比如同一句「对不起呀」，温柔、胆怯、悲伤可能听起来很像。若后一句问得很轻，模型也可能把整个片段判断成悲伤。保留还是重录，应当结合听到的停顿、重音、上下文和表演意图。单凭模型标签不会要求付费重录。

想看细节，可以在「审听记录.json」中查找以下字段。

| 字段 | 含义 |
| --- | --- |
| mood、candidate_mood、final_mood | 初配、候选、定稿的分类结果。没有候选时可能省略候选字段 |
| label、scores、confidence | 得分最高的标签、各标签平均分、最高分。即使分数接近 1，模型也可能听错 |
| windows | 每个分析窗口的相对起止秒数与最高分标签 |
| consistent | 所有有效窗口的首选标签是否相同。只有一个窗口时，这一项不能证明表演稳定 |

本机先把单声道 24 kHz 旁白低通重采样为 16 kHz，再将浮点波形送入 ONNX 模型。每个窗口最长 4 秒，短片段末尾补零，长片段均匀取窗，覆盖首尾。模型内部进行归一化并给出九类分数。程序对窗口分数取平均。有效信号不足或短于半秒时返回未知。多窗判断互相矛盾时，程序不依据情绪类别提出冲突提示。中性也可能是恰当的表演。

## 来源与许可

[emotion2vec+ base 模型卡](https://huggingface.co/emotion2vec/emotion2vec_plus_base)列出原模型的语音输入与分类次序。原模型由 [emotion2vec 团队](https://github.com/ddlBoJack/emotion2vec)发布。本机使用 [yj000018 提供的 ONNX INT8 转换版](https://huggingface.co/yj000018/eya-emotion2vec-onnx/tree/570348794bec1425e3cf3829716244d750f43e0a)。[原始标签](https://huggingface.co/yj000018/eya-emotion2vec-onnx/blob/570348794bec1425e3cf3829716244d750f43e0a/e2v_labels.json)按次序显示为愤怒、厌恶、恐惧、开心、中性、其他、悲伤、惊讶、未知。

权重独立下载，遵循 [FunASR 模型开源协议 1.1](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)，Copyright © 2023 Alibaba Group。使用、复制、修改和分享时请保留模型名、来源和作者信息。协议包含参考与学习用途说明。主包的 MIT 许可只覆盖相应代码，商业使用或再次分发模型前请核对模型的适用条款。

安装器仅下载固定版本的 `e2v_base.int8-web.onnx`，共 119,128,801 字节。SHA-256 为 `dd0e2e58e50c035487f6ad618f0aec424a30a5243c64d12c8fd49dadae77a6cd`。
