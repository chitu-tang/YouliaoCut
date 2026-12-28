@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "root=%~dp0"
if not exist "%root%.runtime\ready" goto setup
if exist "%root%.venv\Scripts\python.exe" goto run
:setup
call "%root%install.cmd" || exit /b 1
:run
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PATH=%root%.runtime\bin;%root%.venv\Scripts;%PATH%"
"%root%.venv\Scripts\python.exe" "%root%studio.py" %*
exit /b %errorlevel%
