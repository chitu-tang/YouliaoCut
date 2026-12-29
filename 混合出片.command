#!/bin/sh
cd "$(dirname "$0")" || exit 1
echo "友聊剪辑  首次安装会联网下载软件和普通话音色。剪辑只在本机进行。"
if [ -e story.json ] || [ -L story.json ]; then
    echo "本次读取 story.json 和「我的素材」里的已确认素材。"
    sh youliao --quick --mix --media 我的素材 && exit 0
else
    echo "未放入 story.json，先用随包照片和插画做《谁碰碎了月亮》。"
    sh youliao --quick --mix --plan examples/moon-mix.json --media examples/moon-media && exit 0
fi
echo "请保留上方报错，打开 先读我.txt 查看帮助。"
if [ -t 0 ]; then
    printf '按回车键关闭窗口。'
    read -r answer
fi
exit 1
