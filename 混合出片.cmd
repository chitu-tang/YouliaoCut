@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
echo 友聊剪辑  首次安装会联网下载软件和普通话音色。剪辑只在本机进行。
if exist story.json goto custom
echo 未放入 story.json，先用随包照片和插画做《谁碰碎了月亮》。
call youliao.cmd --quick --mix --plan examples/moon-mix.json --media examples/moon-media
goto result
:custom
echo 本次读取 story.json 和「我的素材」里的已确认素材。
call youliao.cmd --quick --mix --media 我的素材
:result
if errorlevel 1 goto fail
popd
pause
exit /b 0
:fail
echo 请保留上方报错，打开 先读我.txt 查看帮助。
popd
pause
exit /b 1
