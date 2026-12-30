# 用 WorkBuddy 或豆包工作做第一条片

新项目先读 [v0.11 混合剪辑](MIX.md)。用 `--media` 选择核过来源的画面，按字幕切入实拍、照片或录屏。图解与原画可单独使用，也可作缺素材时的备选。全实拍稿按混剪手册设置。双击「混合出片」可运行随包示例。

先[下载主包](https://github.com/chitu-tang/YouliaoCut/releases/latest/download/YouliaoCut.zip)，解压，再按[首页步骤](README.md)双击「整篇连读」试做《月亮》。确认 **videos** 中出现你刚做出的 MP4。这样可以先分清问题出在电脑上的剪辑程序，还是助手的文件权限。

编导、绘图、智能配音、导演、剪辑、审片、复用组件及署名设置都在主包内。默认不署名。涉及现实问题还需要助手能查阅公开原文。资料检索只使用公共关键词。请在导出后打开「编导手记.txt」复核来源。

## 最简单的办法

选一个能使用本地电脑的助手，把含有 `SKILL.md`、`DIRECTING.md`、`DRAW.md` 和 `studio.py` 的 **YouliaoCut** 文件夹选作工作目录。直接把这句话发给它。

```text
请读当前文件夹里的 SKILL.md，给我做一条有旁白、字幕和动画的短视频，讲清楚从一本书的第五页读到第十页，一共读了几页？做好后发我能点开的 MP4。
```

助手能读文件、保存分镜、执行本地程序时，就能按包里的流程工作。**到这一步可以先试，不用额外上传任何技能。** 如果希望每次都能在菜单里选「youliaocut」，再按下面的方法导入。

## 想选豆包语音 3.0

WorkBuddy、豆包工作和其他本地助手都可以按同一份 [随包说明](DOUBAO.md) 准备分镜。使用豆包工作不会自动开通火山引擎语音服务。默认配音在本机完成。

需要云端配音时，请助手把本期分镜保存到主目录的 story.json，先核对本次待发旁白和预计费用。想一次讲完整篇，双击主包里的「整篇连读」选 1，参照 [CONTINUOUS.md](CONTINUOUS.md) 操作。旧版逐镜返修选「智能审听」。密钥只在自己的终端中输入，不要粘贴给助手。部分平台不能直接运行终端，仍可用这条分镜交接路径。

## 腾讯 WorkBuddy 电脑版

1. 新建本地任务，在输入框左下角点「选择分组」，选择本地文件夹 **YouliaoCut**。[官方图解](https://www.codebuddy.cn/docs/workbuddy/Create-Task)
2. 可选操作。下载 [youliaocut-skill.zip](https://github.com/chitu-tang/YouliaoCut/releases/latest/download/youliaocut-skill.zip)，保留压缩包。在左侧「专家·技能·连接器 → 技能 → 添加技能 → 上传技能」选择这个小包。在「已安装」确认启用。自制包要从上传入口导入。[官方技能说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
3. 新开任务，仍选 **YouliaoCut** 文件夹，在输入框里选已安装的 `youliaocut` 技能，输入或口述选题。[输入框说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Task-Bar)
4. 保留默认权限，按需核对本地脚本和下载提示。无需开启完全访问。[权限说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)

## 豆包工作电脑版

1. 点「新工作任务」，选「本地电脑」。点输入框下方「项目 → 通过本地文件夹创建项目」，选 **YouliaoCut**。任务进行时让电脑和客户端保持运行。[工作任务模式](https://www.doubao.com/work/docs/zh-cn/articles/047323472965-work-task-mode) · [项目说明](https://www.doubao.com/work/docs/zh-cn/articles/998584058135-projects)
2. 可选操作。点左侧「插件·技能·伙伴 → 技能 → + 添加 → 上传技能」，选主包里的 **adapters → youliaocut** 这个小文件夹，里面直接放着一份 `SKILL.md`。这是和上面小压缩包相同的入口。[官方技能说明](https://www.doubao.com/work/docs/zh-cn/articles/081010973544-skills)
3. 在刚才的本地项目中新建工作任务，输入 `/` 或 `@` 搜索 `youliaocut` 并选中，或用「更多技能」选中，发出选题。

**区分两个文件夹。** 导入技能时只选小包或小文件夹，里面只有公开的文字说明。实际做片时，工作目录仍选整个 **YouliaoCut**。不要把已经制作过视频的整个文件夹、运行环境或个人素材上传到技能管理页。

## 怎么判断真的跑通了

- **导入成功**　能在新任务里搜到技能。此时还不能确认电脑可以做片。
- **运行成功**　`videos` 新增一个带日期时间的 MP4。点开，能听见普通话，画面和字幕讲的是刚才给的新选题。随包的 `demo/candles.mp4` 是预先做好的展示片。
- **只能生成文件**　请助手按主包里的 `SKILL.md`、`DIRECTING.md`、`DRAW.md` 给出完整 `story.json`。放在「一键出片」旁边，已有同名稿件先备份移走。双击一键出片完成合成。若编导数据校验失败，让助手根据报错修正该文件，保留原稿。
- **完全不能访问本机**　先确认选的是本地任务，再检查账号、企业策略和目录权限。不能运行程序时无需解除安全限制。没有文件交付能力的纯聊天模式无法独立完成本机合成。

## 验证范围

小包和主包均通过 WorkBuddy 自带的技能格式检查及通用技能结构检查。已验证 Apple 芯片 Mac 上的本地配音、绘图、导出和工程重放。操作入口依据两家官方文档，尚未分别使用两个平台的实际账号完成从导入到出片的全流程。客户端版本、权限、网络和助手生成分镜的质量都会影响结果。
