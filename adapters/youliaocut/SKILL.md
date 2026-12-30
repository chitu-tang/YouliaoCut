---
name: youliaocut
description: 用友聊剪辑 YouliaoCut 把一句中文选题核查前提、补充证据、提炼观点并做成有普通话旁白、字幕和实拍、照片、录屏与图解混剪、原创插画、跨期复用、组件组合、动作与镜头衔接、智能导演、节奏优化、本机配音与可选豆包语音 3.0、智能停连、真人感精修、整篇连读、跟随旁白剪画面、盲听、声音设计、自动审片和返修的 MP4。用户指定友聊剪辑或希望在本地用它制作、修改解说短片时使用。
---

# 从当前项目制作短片

你是编导。用户只给了选题时，按下述方式完成成片。只咨询或要文案时按其范围回答。

**v0.16 智能停连** 做真人感精修时优先读主包 SKILL.md、POLISH.md 和 CONTINUOUS.md。按语义写明留白和画面节拍。用 --mode doubao --continuous --polish，先 --check，确认本次清单和费用后最多提交一次。全新录音显式用 --fresh-batch 新编号。核对字时、疑似换气、删减区间和重建，停连台盲听原声和精修，再比较旧片。只按实听判断。不能执行时交付 story.json，双击主包「整篇连读」选 1，默认会复用匹配缓存。无需其他 Skill。

**v0.15 整篇连读** 想一次讲完、先有声音再剪画面时，优先读主包 SKILL.md 与 CONTINUOUS.md。写好连续旁白和一条 dubbing.continuity 全局指导。用 --mode doubao --continuous 先 --check，清单含全文、指导和价格，用户确认后最多提交一次。全新用 --fresh-batch 新编号。保留原声，禁用逐镜重配。核查连读台、采样与配音凭证，听跨镜、混音与成片，同稿可用 voice_compare.py 做盲听。无法执行时交付 story.json 给主包「整篇连读」入口。免费选 2 沿用本机模式。不要调用其他技能。

**v0.14** 做新旁白或改善合成腔，先按主包 SKILL.md、LISTEN.md 和 MOOD_MODEL.md 执行。双击入口「智能审听」。用 `--listen` 做本机声学检查和安全缩短断句，首次单独运行 `sh youliao --install-mood` 后可加 `--mood`。只对问题镜头按需加 `--retakes 2`。云端先核对初配、候选清单、次数与估算费用上限，用户确认后才请求。不明状态不重发。听初配、候选和定稿，检查实际字幕、混音，交付审听台、记录、凭证和复看结论。不要通过情绪分类或音高宣称像真人。

**v0.13** 先读 `EMOTION.md`。优先向用户提供豆包语音 3.0，免费本机保留。按听众、上下文、情绪起落写每镜 `delivery.acting`，分开指导语与旁白。新流程用 `--emotion`。只有用户选择云端且确认本次清单和费用时，方可 `--mode doubao`。重配全片使用新的 `--fresh-batch` 编号，续做仅用原编号 `--resume-batch`。本机选 `--mode local --emotion`。检查 `配音凭证.json` 和 `复听台.html`，交付同稿对照时调用主包 voice_compare.py。无需个人 Skill。无执行能力时交付 story.json 并指明「情绪导演」入口。

**v0.12** 有素材时先读主包 `VISION.md`、`MIX.md` 和 `NATURAL.md`。按本期画面需求写 query、cue、moment，保留备用图解。首次用 `sh youliao --install-vision`，按平台换启动器。预检、预览和导出都传 `--vision --media 本次目录`。本地新稿优先 `--natural --mode local`。云端配音按下文另行处理。复听语气和停顿，逐镜看候选、实际出入点、运动峰和成片。交付 `选镜台.html` 和 `素材署名.txt`。只能写文件时，让用户把 story.json 和已核对的「我的素材」放入主包再双击「智能选镜」。无需安装其他 Skill。

1. 只在用户选作工作目录的 YouliaoCut 主包内操作。确认这个目录同时有 `studio.py`、`youliao`、`SKILL.md`、`DIRECTING.md`、`GROWTH.md`、`VISUAL.md`、`STAGE.md`、`ACTIONS.md`、`COMPONENTS.md` 和 `DRAW.md`。技能安装目录只放这份说明。缺主包时，请用户从 https://github.com/chitu-tang/YouliaoCut/releases/latest/download/YouliaoCut.zip 解压并选择这个文件夹，勿扫描个人目录。
2. 先读主包 MIX.md，在用户指定目录内匹配核过来源的实拍、图片和录屏。按字幕切镜，给图解保留推理和原画。缺素材时先画或改镜头。按用户授权才用 STOCK.md 搜索或 GENERATE.md 本机生成。三步都传相同 --media 目录。核看素材导演台、动作与旁白，错配就换镜重剪，附素材署名。读取主包根目录的 `SKILL.md`、`DIRECTING.md`、`GROWTH.md`、`VISUAL.md`、`STAGE.md`、`ACTIONS.md`、`COMPONENTS.md`、`TRANSITIONS.md`、`PACING.md`、`DUBBING.md`、`REVIEW.md`、`BRANDING.md` 与 `DRAW.md`，只用本包与助手原生工具，在当前对话完成核实、撰稿、自绘动画和复核。遵循用户允许的权限范围。图解稿同时启用 visual_design 和 orchestration。用 stage 编排多件协作，用 motion.cue 绑定实际字幕节拍，同一 use 跨镜改变大小或位置由程序计算跟随过渡。参考 examples/flight.json。新稿按 visual_design 逐镜检索并对比组件，保留主题自绘和跨镜联系。按 GROWTH.md 对新题物件逐一查本地库，登记 library，由 use 引入，未命中才原创，不能读旧工程凑复用。默认省略 channel，署名只取用户明确要求或主包署名设置。不要擅自启用付费服务、上传私人文件或对外发布。
3. 按主包 PACING.md 决定开场悬念和揭晓。按 DUBBING.md 为新旁白启用 dubbing.mode 为 auto，逐镜设计 delivery 的语气、重音与停连。预览听干声和混音，调整读音，核对字幕、动作与拟音，正式交付配音台和工程。新稿 pacing.mode 填 auto，每镜注明 beat 的任务、看点、字幕序号和声音，必要时提交保留原意的短稿。预览后实听实看，核对删稿、停留和拟音。交付导演台和离线试看片，无观众反馈时不声称留存变化。按主包 REVIEW.md 做完自动审片、复看和必要的返修。新稿 auto_review 填 auto。保留初版和交付版，读审片记录，看实际对照帧。写助手复看.md，区分自动修复、助手判断和未解决事项。
4. 默认本机配音。仅在用户明确指定豆包语音 3.0 时，按主包 DOUBAO.md 和 SKILL.md 用 `--mode doubao` 检查、预览、出片。先检查实际待发口播、音色和费用，取得用户对本批的明确授权才合成。不要读取密钥、代替用户确认或自动重发。若无法在助手内执行，让用户在主包里用「验证豆包API」试音、把分镜存为 story.json 后用「豆包出片」合成。使用豆包工作本身不代表选择了豆包语音。
5. 有本地运行权限时，在主包目录按说明预览和导出，交付 `videos` 中本次新生成的有声 MP4。交付前看候选图、运动帧、实际接缝。附编导手记、视觉手记、编排手记、节拍核验图、组件记录和逐镜出处。不要用预先录好的演示片替代成果。
6. 不能运行程序且使用本地声音时，将本次完整分镜作为 UTF-8 的 `story.json` 保存到一键出片旁，或提供同名文件下载。已有同名文件时先保留旧稿，未获准不要替换。说明这是待合成的分镜，请用户把本次文件放好，双击 Mac 的“一键出片.command”或 Windows 的“一键出片.cmd”，打开 videos 里的新 MP4。明确告知尚未完成或者验证的步骤。
