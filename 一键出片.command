#!/bin/sh
cd "$(dirname "$0")" || exit 1
echo "友聊剪辑  第一次使用会联网下载工具和普通话配音，请保持窗口打开。"
if sh youliao --quick; then
    exit 0
fi
echo "这次没有完成。请保留上方报错，打开 先读我.txt 查看帮助。"
if [ -t 0 ]; then
    printf '按回车键关闭窗口。'
    read -r answer
fi
exit 1
