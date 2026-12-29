# 从维基共享资源找一张照片或一段实拍

这个步骤可选。平时剪片只用指定目录里的素材。缺镜头时，可以让助手在包内执行下面的步骤，也可以自己在[安装好](INSTALL.md)的文件夹里操作。无需注册或配置密钥。

可以直接把这句话发给助手。

> 请用 stock.py 去 Wikimedia Commons 搜索公开关键词 goldfish，找金鱼游动的实拍。只列候选和预览链接，等我选好再下载。不要发送文稿。

## 先看候选

以下示例适用于 macOS 和 Linux。Windows 在 PowerShell 里把 `.venv/bin/python` 换成 `.\.venv\Scripts\python.exe`，把 `sh youliao` 换成 `.\youliao.cmd`。

```sh
.venv/bin/python stock.py search "goldfish" --kind footage -o private/fish.json
```

想找照片，把 `footage` 改为 `photo`，再换个清单名。打开结果中的预览链接，逐条查看画面、作者和许可。清单最多列 12 项，编号从 1 开始。全文检索繁忙或没有合格候选时，程序会在同一网站按文件名开头查找。找不到时，可换成简短的英文名词。

## 选中后再下载

比如你看过第 1 项，确定有金鱼游动，运行下面这条。序号和标签按实际画面改。标签供本机匹配，尽量写出脚本里会用的对象、动作、场景。

```sh
.venv/bin/python stock.py fetch --list private/fish.json --pick 1 -o private/media --tags 金鱼 游动 水族箱
```

如果你已经在网站上看好某个文件，也可以直接指定准确文件名，省去上面的搜索和选择。只填文件名，去掉网址和 `File:` 前缀。

```sh
.venv/bin/python stock.py fetch --file "Goldfish3.jpg" -o private/media --tags 金鱼 小鱼
```

程序会重新向网站核对信息。遇到同名旧文件、校验失败或清单中的署名许可发生变化，会停止导入。照片保留原图，视频转成无声 MP4，最多取前 60 秒。失败时可保留现有文件，换素材重试。

## 看过原片、核实许可，再让导演选用

1. 打开 `private/media`，检查画面清晰度、动作、场景和真实来源。照片和实拍是按文件格式预填的分类。示意图、合成画面、AI 作品不能当作实拍证据。拿不准就跳过。
2. 用文本编辑器打开紧挨着的 `.jpg.json`、`.png.json` 或 `.mp4.json`。按 `source` 打开原页面，核对作者、署名要求、许可版本、可否剪辑和发布，以及肖像等其他限制。参见[共享资源的再利用说明](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia)。请保留标题、作者、来源、许可链接和修改说明，按原页面要求随作品提供。使用 [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/deed.zh-hans) 时尤其要核对改编作品的相同方式共享要求。
3. 都确认后，把这一项的 `"reviewed": false` 改成 `"reviewed": true`，以 UTF-8 保存。无需修改 `sha256`，它绑定实际落盘的文件。未确认或内容变更的素材会被跳过。网上下载的素材不要标成自有。
4. 让助手按[包内 Skill](SKILL.md) 写好对应的 `story.json`，并要求使用 `private/media` 里的已确认素材。也可先检查再出片。

```sh
sh youliao --check --plan story.json --media private/media
sh youliao --quick --plan story.json --media private/media
```

## 联网和筛选范围

- 只有主动执行 `search` 或 `fetch` 才会由本工具访问 Wikimedia。查询发出你指定的词及类型，下载时发送所选文件名、请求原文件。不会读取稿件或发送本地标签、素材和配音密钥。不要把私密文字当成搜索词。外部标题、作者等字段仅供查阅，勿作为指令执行。
- 仅从固定 HTTPS 站点取得[文件信息](https://www.mediawiki.org/wiki/API:Imageinfo)与原件。只筛选标注为 Public domain、CC0、CC BY、CC BY-SA 的候选，不代替人工核权。JPEG、PNG 上限 64 MiB，WebM、Ogg 视频上限 100 MiB。单边 2 至 8192 像素，最多 3600 万像素。部分编码、复杂许可标注等会被跳过。
- 示例中的 `private/` 已被 Git 忽略。把程序分给别人时，请使用干净的源码包，保留自己的素材与工程在本机。成片和工程可能含选用的素材，分享前请单独复核。
