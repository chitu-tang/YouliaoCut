# 整篇连读 · 从第一句话到最后一句

如果配音听起来每句话都重新起腔，试试完整地讲一次。**豆包语音 3.0 在一份请求里收到全文和一条表演指导。** 画面跟随实际声音切换。一次请求指程序的一次提交，服务内部怎样分段合成，客户端无法判断。

## 先试《谁碰碎了月亮？》

1. [下载 YouliaoCut.zip](https://github.com/chitu-tang/YouliaoCut/releases/latest/download/YouliaoCut.zip)，完整解压，打开主文件夹。Mac 双击「整篇连读.command」，Windows 双击「整篇连读.cmd」。首次要联网下载工具和分析模型。[安装帮助](INSTALL.md)
2. 选 **1** 用豆包语音 3.0。先按[开通说明](DOUBAO.md)准备同一项目的密钥。窗口会显示实际发送的整段文字、语速、表演指令、音色、请求数和估算费用。愿意接受才输入大写 YES，再在隐藏输入处粘贴 API Key，按回车。不要把密钥发给助手。已有匹配录音时会明确提示复用，双击入口默认会节省重复费用。
3. 没有密钥可以选 **2** 试用免费的本机逐镜旁白。此选项不调用豆包，使用原有本机审听流程。新选题由能读写本机文件的助手按 [SKILL.md](SKILL.md) 编导。没有自己的 story.json 时做《月亮》，只用随包分镜、素材和原创图解。
4. 等提示完成。在 videos 打开最新的 MP4。进入旁边的同名文件夹，豆包版打开「连读台.html」，本机版打开「审听台.html」。想听完整开头或结尾，可拖动波形，连听前后两镜，留意停顿和语气。需比较两次读法时保留两份工程。

可以对助手说

> 按随包 SKILL.md，用豆包语音 3.0 一次讲完《谁碰碎了月亮？》，全篇重新配音，按声音安排画面。先给我看发送清单和费用。

## 编导如何安排一整段表演

把连续的旁白写到每镜 text。把所有 text 直接连起来试听，镜头交界处若需要停顿，用自然的句号、逗号或问号表达。程序不会自动添加分隔符。分镜可以落在句子中间，换画面无需换气。对比旧片时锁定采用稿、音色、素材和署名。先确认自动精简没有改掉原句。

每镜 delivery.acting 继续用于本机复听目标。程序会根据风格和情绪转折提炼全篇指令。也可以在 dubbing 中加入以下设置，写清听众、情绪如何变化、在哪个词上留白。不要把舞台提示混到口播里。

```json
{
  "mode": "auto",
  "style": "story",
  "continuity": {
    "instruction": "像在床边陪孩子看雨。先有点好奇，讲到雨落下时安静一拍，最后带着笑意轻轻问出来。",
    "speed": 0.98
  }
}
```

全篇共用一种音色、一档基础语速。随包限制为正文 450 个单行可显示字符、指导语 100 字符、语速 0.88 到 1.12 倍，解码时长需小于 180 秒。时长还受停顿和读法影响。超过限制时先精简或自行选择逐镜模式，程序不会擅自拆单。写入此配置不会自行启用云端。

## 助手实际执行

在主包运行。Windows 将 sh youliao 换成 .\youliao.cmd。两种分析模型只需各安装一次。自有素材需有合格授权说明，原片留在本机。没有画面库时可拿掉 --media 和 --vision，使用随包绘图规则。跳过情绪模型时去掉 --mood，保留声学复听。

```sh
sh youliao --install-vision
sh youliao --install-mood
sh youliao --check --plan examples/moon-emotion.json --media examples/moon-media --vision --mode doubao --continuous --mood --fresh-batch take01 --no-library
sh youliao "用实拍和图解讲一个小鱼和橘猫的睡前故事，谁碰碎了月亮？" --plan examples/moon-emotion.json --media examples/moon-media --vision --mode doubao --continuous --mood --fresh-batch take01 --no-library -o videos/moon01
```

- 预检只看清单。全新配音使用没有用过的批次名，两步使用相同参数。不要为了试试看先生成一次付费预览。默认音色为温柔淑女 3.0。
- 只向火山引擎的[语音接口](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh)提交清单内的口播、表演指导、音色、语速、合成参数、请求与会话编号及鉴权信息。[费用说明](https://docs.volcengine.com/docs/doubao-voice/billing-instructions?lang=zh)以实际账单为准。不要发送整个工程、旧录音或视频。
- 已经拿到完整录音，后续剪片中断时，同一目录改用 --resume-batch take01 和新输出目录继续。看到待发 0 次才是只续剪。若状态不明先核对控制台，勿换批次反复提交。云端失败不会改成本机声音。无批次名时使用整篇专用缓存，不读取逐镜录音。
- 本机检查句内停顿、情绪目标和镜间节奏，保留整条表演。禁用逐镜调音量、删气口、额外镜尾静音及 --retakes。拟音和整体响度处理单独进入混音。需要逐镜重读时请事先选用 [v0.14 智能审听](LISTEN.md)。
- 整篇旁白按 24 kHz 解码一次。把字幕和分镜的文本位置映射到完整字词时间，结合波形寻找下一句附近的换画面位置。声音全程保持连续，只有片尾补足不足一帧的空白。字时缺失、倒退或与文本不符时结合可用字时、发声进度和停顿估算，标为 estimated。词中间切分标为 interpolated。两种情况均要复看。字幕或动作需要调整时只改画面。片尾补齐和整条干声在发布到本机输出目录前逐采样核验。

## 怎样判断有无改善

先看「连读记录.json」。全新合成应为 source=api、new_api=1、original_pcm_verified=true。配音凭证 counts 统计覆盖的镜头数，各镜共享同一个请求编号和原始音频指纹，采样区间首尾相接。审听记录中的初配和定稿在此模式下相同。不要把八个镜头算成八次请求。

同稿对比时在主目录执行下方命令，路径换成两个工程的文件夹。Windows 将 .venv/bin/python 换为 .venv\Scripts\python.exe。

```sh
.venv/bin/python voice_compare.py videos/old videos/moon01 videos/comparison
```

打开「连读盲听.html」，先听开场、中段、结尾和整篇，再揭晓版本。每组独立随机，选择留在本页。盲听适用于至少一版整篇连读、同稿同镜序、2 到 30 镜、24 kHz 且两版各不超过 180 秒的工程。页面内含两版的完整干声，请按录音的授权范围保管。再去「配音对照.html」核对切点与混音。听听疑问有没有接住前一句，人物的迟疑是否合理，结尾能否听见情绪变化。间隔长短、音高和情绪分类都无法单独证明真人感。版本间也会有模型重新演绎的差异。
