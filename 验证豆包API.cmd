@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH="
set "PYTHONHOME="
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -BsE -X utf8 doubao_probe.py
) else (
  py -3 -BsE -X utf8 doubao_probe.py
)
pause
