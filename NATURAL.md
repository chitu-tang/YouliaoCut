# 让本机旁白连起来说

想让小鱼说完「你听」再等一等，或让一句话跨两行字幕继续读，可以请助手用这条指令。

> 用本机连读给《月亮》配音，保留原稿。先用故事音色 33，再用 19 读同一段，让我试听开头、雨滴落下和结尾。

首次安装需要下载模型。安装好后，连读使用随包安装的 Kokoro 中文模型，可以离线运行，不需要账号、录音或其他 Skill。声音仍是 AI 合成，短句、轻声和情绪转折可能生硬。若用户明确要求豆包语音 3.0，请按[豆包指南](DOUBAO.md)执行，不能用本机配音冒充。

## 给助手的操作步骤

1. 读[配音指南](DUBBING.md)，确定采用稿、语气和需要等待画面的地方。用 `--natural --mode local` 启用连读。已有录音或手工剪点走原声流程。连读不能与 `--mode doubao`、`--mode say`、`--voice` 或 `--dub off` 同用。
2. **保留整句。** 字幕换行、语气标签和重音都不必让模型重新起腔。语气会影响语速和轻重。保留模型的音高，不另行移调。一个连读段标一个重点词，标得多时只轻提第一个匹配项。
3. **只在有意等画面时设停顿。** 在非末条字幕后用 `delivery.cues` 的 `pause_ms` 增加静音。符合条件的相邻短句先一起读，再在句末安静处切开并加静音。找不到合适的空隙就分开重读，避免硬切人声。局部指定 `speed` 也会单独合成。镜尾留白用 `beat.hold`。
4. **听完再导出。** 在「配音台.html」听开场有没有多出一个音，听「一滴雨」的变调和「谁」的口语读法，再听水滴声有没有盖住字。若需改读音，沿用 `dubbing.readings`。换音色后重新合成，核对字幕、剪点和拟音，别套旧时间轴。

## 在同一份稿子上试听

在解压后的 YouliaoCut 文件夹里运行以下两行。Windows 在 PowerShell 中将开头的 `sh youliao` 换成 `.\youliao.cmd`。

```sh
sh youliao --check --natural --mode local --plan examples/moon-mix.json --media examples/moon-media
sh youliao "月亮连读试听" --preview --natural --mode local --plan examples/moon-mix.json --media examples/moon-media -o drafts/natural-01
```

第二行只生成预览。再试一个音色时，加 `--speaker 19` 并把输出目录换成 `drafts/natural-02`。选定后去掉 `--preview`，把输出目录换成新名字，就能导出成片。若要对比旧效果，用原始示例稿，去掉 `--natural` 和另加的音色参数。

- 连读按风格推荐音色。故事 `story` 用 33，讲解 `explain` 用 58，聊天 `talk` 用 19。可用 `--speaker` 指定其他本机音色。
- 旧稿首次加 `--natural` 时会启用配音，并改用连读的音色和基础语速，保留局部语速、读音和停顿。旧稿不加这个选项时维持原配置。
- 新稿也可以直接在根级写 `"dubbing":{"mode":"auto","natural":true,"style":"story","speaker":33,"speed":1}`。已这样保存的稿子会沿用音色与语速。要恢复旧设置，使用原始旧稿。
- 在工程的 `voice.json` 里核对 `engine`、`sid` 和 `natural`。每段的 `shared_take` 为真表示这几段来自同一次连读。段数和额外静音数只说明如何处理音频，无法证明真人感有所改善。
