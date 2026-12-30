# 用命令行制作和修改视频

**v0.16 智能停连**　见 [POLISH.md](POLISH.md)。用 `--mode doubao --continuous --polish` 在一条完整录音上优化停顿。--polish 隐含 --continuous，保留原声，另存停连记录和停连台。只需整篇原声时去掉 --polish。

**v0.15 整篇连读**　先读 [CONTINUOUS.md](CONTINUOUS.md)。使用 `--mode doubao --continuous`，可加 `--mood`。一次合成，原声连续，按字时和气口剪画面。全新录音使用 `--fresh-batch` 加新编号，先预检。不能同时指定正数重配次数。

**v0.14 智能审听**　双击「智能审听」，或见 [LISTEN.md](LISTEN.md)。`--listen` 开启本机声学检查和保守静音修复，`--install-mood` 单独安装可选模型，`--mood` 开启本机情绪分类。重配次数上限用 `--retakes 2`，可选 0 到 4，命令行默认 0。明确选择豆包后核对最大请求数和费用。审听与重配都隐含 `--emotion`。

**v0.13 情绪导演**　先读[情绪导演与整期重配](EMOTION.md)。双击「情绪导演」可在豆包 3.0 和免费本机连读之间选择。`--emotion` 启用逐镜表演、来源记录和复听，加 `--fresh-batch` 重配整期。下文保留旧模式的命令。

## v0.12 中文图文匹配和本机连读

```sh
sh youliao --install-vision
sh youliao --quick --plan examples/moon-vision.json --media examples/moon-media --vision --natural --no-library
```

`--vision` 在本机对比文字、真实视频帧和照片，再按旁白选片段。`--natural` 启用本机中文连读。两个选项可单用。见[选镜及剪点](VISION.md)、[更换音色与听对照](NATURAL.md)。

新项目先读 [v0.11 混合剪辑](MIX.md)。用 `--media` 选择核过来源的画面，按字幕切入实拍、照片或录屏。图解与原画可单独使用，也可作缺素材时的备选。全实拍稿按混剪手册设置。双击「混合出片」可运行随包示例。

请先[安装](INSTALL.md)。在解压后的文件夹里执行 `sh youliao --quick` 可复刻蜡烛样片。有 `story.json` 时优先用它。也可以执行 `sh youliao --quick --plan examples/diagram.json` 试做剪纸示例。以上入口会把 MP4 和同名工程目录放进 videos。下文介绍自选模型及常规命令。

## v0.10 可选豆包语音 3.0

`--mode doubao` 显式启用云端旁白。`--doubao-voice wenrou` 选温柔淑女（默认），`--doubao-voice youyou` 选悠悠君子。用同一份稿和同一音色检查、预览、出片。下面用悠悠君子示范。

```sh
sh youliao --check --plan examples/moonlight.json --mode doubao --doubao-voice youyou
sh youliao "池塘的月亮" --plan examples/moonlight.json --mode doubao --doubao-voice youyou --preview -o moon-doubao
sh youliao --quick --plan examples/moonlight.json --mode doubao --doubao-voice youyou
```

只有第一条单纯检查并核价。预览和导出会实际配音，合成前在本机终端确认待发口播和费用。用同一项目的火山引擎豆包语音 API Key，按提示隐藏输入或用当前环境的 `DOUBAO_TTS_API_KEY` 提供。不要把密钥写进参数或分镜。不可与 `--dub off`、`--voice`、`--speaker` 或原声混用。旧稿明确关闭了 dubbing 时，如需启用请加 `--dub auto`。首次试音和权限排查见[豆包语音手册](DOUBAO.md)。

`--quick --mode doubao` 必须有当前目录的 story.json 或提供 `--plan`，不会自动朗读蜡烛示例。非交互运行时先在环境中配置密钥，用上面的检查命令核对实际待发清单。仅在用户明确授权该清单和费用后，可在预览或出片命令后加 `--approve-doubao 本次确认码`，把占位文字替换为检查打印的 24 位值。稿件、音色或缓存变化后要重新检查。全部命中缓存时无需密钥和确认码。

## v0.9 智能配音与声音设计

新选题按随包 Skill 开启 dubbing。试着给同一稿换声音，Windows 把开头的 `sh youliao` 换成 `.\youliao.cmd`。

```sh
sh youliao --check --plan examples/pond.json
sh youliao "池塘的月亮" --plan examples/pond.json --preview -o pond-voice
sh youliao --quick --plan examples/pond.json
sh youliao --quick --plan examples/pond.json --speaker 34 --style talk
sh youliao --quick --plan examples/pond.json --dub off
```

未含 dubbing 的旧稿继续用旧配音。加 `--dub auto` 开启新声音，`--style talk|story|explain|auto` 或 `--speaker 3` 也会开启，编号范围 3 至 102。选择 style 只设置全片风格，不会清除已指定的音色和逐镜语气。系统朗读请先 `--dub off`。导演拟音用 `--no-accents` 单独关闭。见 [语气、停顿与读音](DUBBING.md)。

## v0.8 智能导演

新稿在根级开启 pacing。旧稿可加 `--pace auto`，由程序推断每镜用途，按配音和动作调整停留及拟音。语义删改需要助手先给备选短稿。用 `--pace report` 仅分析节奏，`--pace off` 关闭导演，`--no-accents` 关闭新增拟音。自动审片另行控制。原声和手工剪点仍用原声入口。见 [导演手册](PACING.md)。

```sh
sh youliao --quick --plan examples/pond.json
sh youliao --quick --plan examples/pond.json --pace off
sh youliao --quick --plan examples/pond.json --pace report --review report
sh youliao --feedback "videos/本次的同名工程目录" "反馈1.json" "反馈2.json"
```

最后一条只在收到自愿保存的反馈后使用。换成实际路径，可接一份或多份，不要把同一反馈的复制件重复算进去。只输出到终端，不修改视频，不自动收集文件。导演台和手记对照实际导出，试看片仅在导演模式正式出片时提供。试看片意见对应影片指纹，改片后请重新试看。

## v0.7 审片与返修

正式导出默认启用 `--review auto`。要保留剪法并检查，用 `--review report`。复刻旧稿需要跳过这步时用 `--review off`。不要和 `--preview`、`--check` 或组件查询一起用。初版在 review，交付版在 build，审片台可逐帧对照。可在分镜根级设置 auto_review。技术和创作复查的范围见 [REVIEW.md](REVIEW.md)。

## v0.6 智能编排

```sh
sh youliao --check --plan examples/flight.json
sh youliao --quick --plan examples/flight.json
```

组合和跟随需要在根级同时启用 visual_design 和 orchestration。每镜用 stage、draw 或 visual.params 三者之一。检查阶段只有候选，配音后以 orchestration.json 和 build/timeline.json 为准。计数单位是动作节点，含组合生成的文字与连线动画。详情见 [组合](STAGE.md)、[动作](ACTIONS.md)、[跟随](TRANSITIONS.md)。

## v0.5 本机自绘组件库

```sh
sh youliao --library
sh youliao --quick --plan examples/kite-first.json
sh youliao --find 小燕风筝
sh youliao --quick --plan examples/kite-second.json
```

这两次示范用同一目录。第一条自动收入新物件，第二条不含风筝图元，默认从库里按别名匹配。使用 `--refresh-library` 从现有 JSON 重建画册。`--no-library` 在检查、预览和导出时都能禁止本次访问，但需要自含图形的工程。详见 [跨期复用说明](GROWTH.md)。

## 自动视觉设计与署名

```sh
sh youliao --check --plan examples/visual.json
sh youliao --quick --plan examples/visual.json --no-channel
sh youliao --quick --plan examples/visual.json --channel "小满的放映室"
```

默认新题按 [视觉手册](VISUAL.md) 为每镜描述要看的对象和动作，程序会查找可用组件，生成画面和接缝。你可以看 [完整示例](examples/visual.json) 或 [设置常用名](BRANDING.md)。输出的 visual.json、视觉手记、candidates 图片和 build 里的 transitions 图片分别记录选择和实际渲染帧。原有 0.3 稿件不启用 visual 时照原样播放。仅重放旧稿也能用上面两个署名开关。

## 新题与旧工程

真实世界的问题请让助手按 [Skill](SKILL.md) 读原文、检查前提，再写自含分镜。用 `sh youliao --check --plan drafts/001/draft.json` 在本地验证，运行 `sh youliao --quick --plan drafts/001/draft.json` 合成。默认要求提供编导记录。输出含编导手记.txt、audit.json、sources.txt 及保留出处和镜头关系的 project.json。每次重新合成都不自动访问原文。

没有编导记录的 0.2 及更早工程可用 `sh youliao --quick --legacy --plan old.json` 重放。已有的编导记录或复算约束仍会检查。旧版本重放不代表完成了事实核读。自有音视频剪辑请用 [cut.py 入口](EDITING.md)。

## 已有 AI，终端里给一句选题

下方的单次模型调用只适合能独立算出的题目或明确要求的虚构故事。没有公开核读过程的单次模型输出会拒绝资料解说。需要查证时用上方的完整 Skill。

在 AI 对话里直接交给助手即可。若从终端单独运行，可以自行选一种编导服务。下面的命令都在解压目录执行，Windows 使用 `.\youliao.cmd` 代替 `sh youliao`。

**已有本地 Ollama 模型**　用实际已安装的模型名替换 mymodel。程序向本机 127.0.0.1 的 11434 端口发出 [Ollama JSON 请求](https://docs.ollama.com/api/chat)，不自动安装或拉取编导模型。推荐能可靠输出复杂 JSON 的模型。请使用确实在本地运行的模型。单独的本地接口不会自动浏览网页，适合可复算问题、明确的虚构故事。

```sh
export YOULIAO_MODEL=mymodel
sh youliao "为什么一本书从第五页读到第十页，一共读了六页？"
```

**已有并登录 Codex CLI**　明确选用时会通过 [codex exec](https://developers.openai.com/codex/noninteractive) 发送选题和公开绘图规范，使用自己的账号、配置和额度，可能计费。程序不会为你创建账户，也不会在失败时自动重复远程请求。

```sh
sh youliao "把一张长方形纸折两次，会留下几条折痕？请说明折法" --ai codex
```

可以在自己的终端设置 `YOULIAO_AI=codex`，之后只需 `sh youliao "另一个新选题"`。若不选服务，也没有提供 --plan，启动器会提示如何选择。不会擅自外发内容或把一句问题念一遍当作解说片。

## 一期视频里有什么

- **看成片**　默认在 episodes 下创建独立目录，build/film.mp4 是 1080p H.264 / AAC 成片。另有封面、字幕、含时间码的分镜、干声及时间线。
- **看过程**　motion.jpg 展示每个自绘镜头的三个位置。check.json 记录每段旁白、总帧数、音画时长和文件指纹。来源或算式在 sources.txt。核验文件能排除空声和编码错误，事实与表现仍需人或助手复核。
- **自己改**　编辑 project.json 的副本，执行 `sh youliao "原选题" --plan 修改稿.json -o revision`。使用 --preview 跳过最终视频编码，--check 只查数据。--plan 模式由当前助手或你自己提供编导结果，命令不会再次调用编导模型。若沿用豆包配音，需显式加上原来的云端配音和音色参数。
- **换声音**　--mode local 使用本机普通话，智能配音开启时用 Kokoro，关闭时用 Piper。Mac 还可用 --mode say --voice Tingting。没有可用语音会报错，静音演示仅在底层明确指定。见 [配音与许可](VOICE.md)。
- **剪自己的录音或视频**　[剪辑说明](EDITING.md) 提供逐行稿、字幕、原声和本地素材入口。需要自绘就看 [图形和动画规范](DRAW.md) 或 [随包 Skill](SKILL.md)。用包内 Python 执行 `-m unittest discover -s tests -v` 运行测试。
