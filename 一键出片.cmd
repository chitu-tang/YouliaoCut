@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
echo 友聊剪辑  第一次使用会联网下载工具和普通话配音，请保持窗口打开。
call youliao.cmd --quick
if errorlevel 1 goto fail
popd
pause
exit /b 0
:fail
echo 这次没有完成。请保留上方报错，打开 先读我.txt 查看帮助。
popd
pause
exit /b 1
