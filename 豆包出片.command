#!/bin/sh
cd "$(dirname "$0")" || exit 1
echo "豆包语音 3.0  会先显示待发送的口播和费用，由你决定是否合成。"
if [ ! -f story.json ]; then
    echo "请先让助手把本期分镜保存为 story.json。不会发送示例。"
    exit 1
fi
if sh youliao --quick --mode doubao; then
    exit 0
fi
echo "这次没有完成。请保留上方报错，打开 先读我.txt 查看帮助。"
if [ -t 0 ]; then
    printf '按回车键关闭窗口。'
    read -r answer
fi
exit 1
