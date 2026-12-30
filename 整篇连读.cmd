@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
if exist story.json goto custom
set "plan=examples/moon-emotion.json"
set "media=examples/moon-media"
echo 没有 story.json，使用随包分镜和素材做《谁碰碎了月亮？》。
goto menu
:custom
set "plan=story.json"
set "media="
echo 使用主目录的 story.json。
if exist "我的素材\" goto ownfolder
echo 没有「我的素材」，使用分镜里的自绘或备用画面。
goto menu
:ownfolder
set "media=我的素材"
echo 已找到「我的素材」，只选有合格授权说明的文件。
:menu
echo 豆包整篇最多请求一次。本机优化停顿，保留原声对听。模型约 119 MB，许可见 MOOD_MODEL.md。首次联网安装。请选择本期的旁白。
echo 1  豆包语音 3.0 · 温柔淑女。需要火山引擎 API Key，可能付费。
echo    云端新请求会先列出待发旁白、表演指令和估算费用，输入 YES 后才提交。
echo 2  免费本机普通话，沿用逐镜模式。无需账号或密钥，配音时旁白留在电脑上。
setlocal EnableDelayedExpansion
set "menu="
set /p "menu=输入 1 或 2，按回车确认。直接回车退出。"
if "!menu!"=="1" goto cloud
if "!menu!"=="2" goto offline
endlocal
echo 已退出。
popd
exit /b 0
:cloud
endlocal
set "mode=doubao"
set "options=--continuous --polish"
goto run
:offline
endlocal
set "mode=local"
set "options="
:run
call youliao.cmd --install-mood
if errorlevel 1 goto fail
if not defined media goto nomedia
call youliao.cmd --install-vision
if errorlevel 1 goto fail
call youliao.cmd --quick --plan "%plan%" --media "%media%" --no-library --vision --mood %options% --mode "%mode%"
goto result
:nomedia
call youliao.cmd --quick --plan "%plan%" --no-library --mood %options% --mode "%mode%"
:result
if errorlevel 1 goto fail
echo 打开 videos 里的新 MP4。进入同名文件夹，豆包请打开「停连台.html」，本机请打开「审听台.html」。
popd
pause
exit /b 0
:fail
echo 本次未完成。请查看上方提示和「先读我.txt」。云端请求状态未知时，请先核实用量再重试。
popd
pause
exit /b 1
