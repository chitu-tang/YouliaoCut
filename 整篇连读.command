#!/bin/sh
cd "$(dirname "$0")" || exit 1

stop_with_help() {
    echo "本次未完成。请查看上方提示和「先读我.txt」。云端请求状态未知时，请先核实用量再重试。"
    if [ -t 0 ]; then
        printf '按回车键关闭窗口。'
        read -r answer
    fi
    exit 1
}

if [ -e story.json ] || [ -L story.json ]; then
    plan=story.json
    media=''
    echo '使用主目录的 story.json。'
    if [ -d 我的素材 ]; then
        media=我的素材
        echo '已找到「我的素材」，只选有合格授权说明的文件。'
    else
        echo '没有「我的素材」，使用分镜里的自绘或备用画面。'
    fi
else
    plan=examples/moon-emotion.json
    media=examples/moon-media
    echo '没有 story.json，使用随包分镜和素材做《谁碰碎了月亮？》。'
fi
echo '豆包整篇最多请求一次。本机优化停顿，保留原声对听。模型约 119 MB，许可见 MOOD_MODEL.md。首次联网安装。请选择本期的旁白。'
echo '1  豆包语音 3.0 · 温柔淑女。需要火山引擎 API Key，可能付费。'
echo '   云端新请求会先列出待发旁白、表演指令和估算费用，输入 YES 后才提交。'
echo '2  免费本机普通话，沿用逐镜模式。无需账号或密钥，配音时旁白留在电脑上。'
printf '输入 1 或 2，按回车确认。直接回车退出。'
IFS= read -r menu || exit 0
case "$menu" in
    1) mode=doubao ;;
    2) mode=local ;;
    *) echo '已退出。'; exit 0 ;;
esac
sh youliao --install-mood || stop_with_help
set -- --quick --plan "$plan"
if [ -n "$media" ]; then
    sh youliao --install-vision || stop_with_help
    set -- "$@" --media "$media" --vision
fi
if [ "$mode" = doubao ]; then set -- "$@" --continuous --polish; fi
sh youliao "$@" --no-library --mood --mode "$mode" || stop_with_help
echo '打开 videos 里的新 MP4。进入同名文件夹，豆包请打开「停连台.html」，本机请打开「审听台.html」。'
