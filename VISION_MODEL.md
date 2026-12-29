# 让剪辑程序看懂中文描述和照片

安装好[主包](INSTALL.md)后，可以直接告诉能在项目中运行程序的助手。

> 请按 VISION_MODEL.md 给这份 YouliaoCut 安装中文图文模型，先用随包的满月照片验证。我的原片留在本机。

模型首次安装从 Hugging Face 下载约 191 MB 的公开权重和词表，保存到主包的 `.runtime/vision`。使用 CPU 推理，无须专用显卡、模型账号、API 密钥或其他 Skill。安装命令只获取指定文件。分析在本机进行，照片、视频帧、中文描述都留在本机。

## 自己操作

进入解压后的 YouliaoCut 目录。Mac 或 Linux 执行

```sh
.venv/bin/python vision_model.py --install
```

Windows 在 PowerShell 执行

```powershell
.\.venv\Scripts\python.exe vision_model.py --install
```

看到“通过本机图文测试”，说明模型已经用随包照片完成一次真实匹配。去掉 `--install` 重新运行，只做离线校验和试算。失败时检查网络、可用内存和存储空间。再次安装会跳过校验已通过的文件。

## 分数该怎么看

模型把一帧画面和一句中文描述分别转换为 512 维向量，归一化后计算余弦相似度。分数越高通常越贴近这句话。分数不能换算成正确率。比较同一句话的候选画面更有意义。把相近题材分开描述，例如“天空中的满月”和“湖里的月亮倒影”。主体、姿势和场景排在前面，模型最多读取 50 个正文词元。

一张图能说明某个时刻画面里有什么。要判断“猫正在抬头”，还要看前后的姿势变化。近似物件、很小的主体、画面文字、方向、精确次数和因果关系都可能误判。整块纯色、一次闪光也可能得到高分。用选镜记录复看真实片段，核对动作、口播与剪点。素材授权、身份和事件真伪仍需另行核实。

## 固定版本与手动安装

源模型为 [OFA-Sys Chinese-CLIP ViT-B/16](https://huggingface.co/OFA-Sys/chinese-clip-vit-base-patch16)。本包使用 [Xenova 的 ONNX 转换版](https://huggingface.co/Xenova/chinese-clip-vit-base-patch16/tree/f26904860903e70e050b8f48255e5f48401816e9)。模型和词表没有打进开源 ZIP，相关权利与项目代码许可分开。请按用途核对上游说明。

无法直接安装时，可在能访问上游的电脑下载下表两项，将它们直接放到 `.runtime/vision`，保留文件名。再运行上述离线校验。校验不通过时不要修改校验值。

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| [model_quantized.onnx](https://huggingface.co/Xenova/chinese-clip-vit-base-patch16/resolve/f26904860903e70e050b8f48255e5f48401816e9/onnx/model_quantized.onnx) | 190842404 | `a2c2849329eafb24100acec5a9421a39f8cb445296444c5c98855b69e5e7a751` |
| [vocab.txt](https://huggingface.co/Xenova/chinese-clip-vit-base-patch16/resolve/f26904860903e70e050b8f48255e5f48401816e9/vocab.txt) | 109540 | `45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c` |
