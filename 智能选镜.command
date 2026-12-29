#!/bin/sh
cd "$(dirname "$0")" || exit 1

stop_with_help() {
    echo "请保留上方报错，打开 先读我.txt 查看帮助。"
    if [ -t 0 ]; then
        printf '按回车键关闭窗口。'
        read -r answer
    fi
    exit 1
}

echo "友聊剪辑  首次使用会联网安装工具、普通话音色和选镜模型。选镜、配音和剪辑在本机完成。"
sh youliao --install-vision || stop_with_help
if [ -e story.json ] || [ -L story.json ]; then
    echo "读取 story.json 和「我的素材」，只选有授权说明的素材。"
    if [ ! -d 我的素材 ]; then
        echo "请在主文件夹创建「我的素材」，放入素材和对应的授权说明。想先试《月亮》，请把 story.json 移到别处。"
        stop_with_help
    fi
    sh youliao --quick --media 我的素材 --no-library --vision --natural || stop_with_help
else
    echo "未放入 story.json，使用随包分镜和素材制作《谁碰碎了月亮？》。"
    sh youliao --quick --plan examples/moon-vision.json --media examples/moon-media --no-library --vision --natural || stop_with_help
fi
echo "打开 videos 里与 MP4 同名的文件夹，双击「选镜台.html」看选镜过程，双击「配音台.html」试听。"
