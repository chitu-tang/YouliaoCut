# 现有稿件、字幕与音视频素材

安装完成后，下文 python 使用 .venv/bin/python 或 Windows 下的 .venv/Scripts/python.exe。直接使用 cut.py 不会调用编导服务。新的 diagram 画面参见 [绘图说明](DRAW.md)。

## 我有一篇稿

```sh
python cut.py examples/hello.txt -o review --mode silent --preview
python cut.py examples/hello.txt -o build-text --mode auto
```

一行是一段，首行可用 `# 标题`。超长段落会继续拆分。程序按可读的关键词规则选择画面，`timeline.json` 会记录原因。auto 优先已有音源，再尝试本机普通话模型，Mac 可回退系统语音。缺少可用语音时会报错。silent 只适合明确要求的静音预览。

### 我有一份录音或者一段视频

将字幕和素材放在同一个项目目录。SRT 必须与源文件从同一时刻计时。下例保留原画面，用字幕切分。只要声音时去掉 `--video`。

```sh
python from_srt.py private/take.srt private/take.mp4 -o private/project.json --video
python cut.py private/project.json -o build-edit
```

默认从第一条字幕起剪到最后一条结束，保留中间空隙。可以给导入命令加 `--max-gap 0.8`，只压缩超过 0.8 秒的间隙。字幕以外可能有人声，请先复听。已烧录字幕的素材可能产生双字幕。输入视频的画面和声音是两个独立字段。单独写 video 不会自动取声。

## 按段修改

直接改写 [示例项目](examples/walk.json) 的副本。下面的两段从同一个录音取声，同时演示换画面和手工校准字幕。时间以秒计。

```json
{
  "title": "我的一天",
  "channel": "街角故事",
  "fps": 24,
  "track": "take.wav",
  "scenes": [
    {
      "text": "早上七点，我出门了。",
      "start": 0.4, "end": 3.4, "pause": 0.2,
      "kind": "clock", "hour": 7, "minute": 0, "to_minute": 0,
      "heading": "早上七点", "sub": "出门",
      "captions": ["早上七点", "我出门了"], "marks": [0.05, 1.4],
      "emphasis": ["七点"]
    },
    {
      "text": "回家时，那盏灯还亮着。",
      "start": 7.2, "end": 10.8, "kind": "bed", "variant": "empty",
      "fade_out": 0.45
    }
  ]
}
```

- 所有素材放在项目 JSON 同级或子目录。每段可用 `audio` 单独指定音源。未设置 `track` 时，独立音频的起止点可省略。时间线按段落排列，可删除试说或移动镜头。
- `captions` 与 `marks` 一一对应。marks 是本段起点之后的秒数。SRT 导入的 `caption_start` 和 `caption_end` 先限定显示窗口，marks 以窗口起点为基准。没有 marks 时会按字数和附近低音量位置估算，不执行语音识别。换录音后重新校时。
- 保留原版时换一个输出目录。反复调同一版时复用输出目录，相同镜头从 `.segments` 缓存读取。片段同时包含字幕，时长或字幕变更可能让后面的镜头一起更新。不要把源素材放在输出目录。
- `--preview` 只做封面、分镜、声音、字幕和时间线。成片支持 720p / 1080p 和 24 / 25 / 30 fps。输出为 H.264 加 AAC。程序还会核对总帧数、音画时长和字幕时序。

## 画面与音效

| kind | 用途与关键字段 |
|---|---|
| cover、moon | 月夜标题。用 lines 指定一至三行，或填 heading、sub。封面用顶层 cover_lines 和 tagline |
| clock | 指针钟。hour、minute、to_minute 用于设置起止时间 |
| chat、feed | 消息气泡用 messages。手机信息流用 items，variant 取 play、fast、stop，reveal 指定揭晓标题的秒数，before 是此前的短句 |
| focus、quote、chapter、stat | 提问、引文、章节、数字。填 heading、sub 和可选的 label |
| compare、turn | 两项比较或一小时里的前五分钟与后五十五分钟。pair 放两条短语，turn 仅用于此时间比例的举例 |
| list、bars、daily | items 可写一至五项。条形图另填同长度的非负 values 和 unit。daily 图标依次是闹钟、消息、餐碗 |
| paper | 研究笔记。label、heading、sub、source 分别放类别、标题、解释与简短文献名 |
| bed、kitchen、dog | 原创卧室、厨房和小狗。卧室 variant 可用 light、tired、empty，小狗可用 door、again。replay 可显示重播标记 |
| image、video | 直接写相应字段的本地路径。可设 video_start 和 fit。fit 为 crop 时居中裁切，默认保留完整画面。视频过短时末帧延长 |

可选的 `effects` 是音效数组。写成 `[{"name":"click","at":0.4,"duration":0.16,"db":-23}]`，表示某一镜头的第 0.4 秒开始一次短促按键。还支持 tick、water、rain、door、swipe。它们由本地代码合成，db 表示相对满幅的增益，范围为 -70 至 -6。强制 silent 模式关闭音效。程序会保留原旁白 narration.wav，使用音效时另生成 mix.wav。

## 复核及分享

在根目录执行 `python -m unittest discover -s tests -v`。测试会生成临时的声音和画面，不需要模型。先看 storyboard.jpg 和 subtitles.srt，再听接缝、查字幕与来源。生成前后都需人工核对事实和素材使用条件。

原始源码包不含声音模型、私有形象、账号或密钥。项目 JSON、输出和缓存中可能含原声、画面和路径。只分享经过检查的源码和示例。代码与原创示例见 [MIT 许可](LICENSE)，站酷快乐体及其许可见 [OFL](assets/OFL.txt)。Python、Pillow、FFmpeg、系统音色和使用者提供的素材遵循各自条款。未打包 FFmpeg、第三方语音模型或任何平台发布功能。
