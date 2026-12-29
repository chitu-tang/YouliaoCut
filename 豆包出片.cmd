@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
echo 豆包语音 3.0  会先显示待发送的口播和费用，由你决定是否合成。
if not exist "story.json" (
    echo 请先让助手把本期分镜保存为 story.json。不会发送示例。
    goto fail
)
call youliao.cmd --quick --mode doubao
if errorlevel 1 goto fail
popd
pause
exit /b 0
:fail
echo 这次没有完成。请保留上方报错，打开 先读我.txt 查看帮助。
popd
pause
exit /b 1
