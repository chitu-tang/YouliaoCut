@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
echo 友聊剪辑  首次使用会联网安装工具、普通话音色和选镜模型。选镜、配音和剪辑在本机完成。
call youliao.cmd --install-vision
if errorlevel 1 goto fail
if exist story.json goto custom
echo 未放入 story.json，使用随包分镜和素材制作《谁碰碎了月亮？》。
call youliao.cmd --quick --plan examples/moon-vision.json --media examples/moon-media --no-library --vision --natural
goto result
:custom
echo 读取 story.json 和「我的素材」，只选有授权说明的素材。
if exist "我的素材\" goto produce
echo 请在主文件夹创建「我的素材」，放入素材和对应的授权说明。想先试《月亮》，请把 story.json 移到别处。
goto fail
:produce
call youliao.cmd --quick --media 我的素材 --no-library --vision --natural
:result
if errorlevel 1 goto fail
echo 打开 videos 里与 MP4 同名的文件夹，双击「选镜台.html」看选镜过程，双击「配音台.html」试听。
popd
pause
exit /b 0
:fail
echo 请保留上方报错，打开 先读我.txt 查看帮助。
popd
pause
exit /b 1
