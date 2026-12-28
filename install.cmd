@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" (
  echo This installer requires x64 Windows 10 or 11. See INSTALL.md.
  goto fail
)
set "PYTHONHOME="
set "PYTHONPATH="
set "VIRTUAL_ENV="
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "UV_CACHE_DIR=%CD%\.runtime\cache"
set "UV_PYTHON_INSTALL_DIR=%CD%\.runtime\python"
set "UV_HTTP_TIMEOUT=150"
set "UV_NO_PROGRESS=1"
if not exist .runtime mkdir .runtime
set "wheel=.runtime\uv-0.14.0-win_amd64.whl"
set "sha=bf2aa77b0798ddc74520593c4a89f37deca603761eec08a792587a934f42ecb3"
echo 1/3  Preparing local Python 3.12
if not exist "%wheel%" goto download
certutil.exe -hashfile "%wheel%" SHA256 | findstr.exe /i /c:"%sha%" >nul && goto extract

:download
curl.exe -q --proto "=https" --proto-redir "=https" -fsSL --connect-timeout 25 --max-time 240 --retry 2 "https://files.pythonhosted.org/packages/bf/58/06a44d31faa6c149eb8ff52b5f8788a1a7ab49a99600d648c49c96d0f53d/uv-0.14.0-py3-none-win_amd64.whl" -o "%wheel%.part" || goto fail
certutil.exe -hashfile "%wheel%.part" SHA256 | findstr.exe /i /c:"%sha%" >nul || goto fail
move /y "%wheel%.part" "%wheel%" >nul || goto fail

:extract
tar.exe -xOf "%wheel%" uv-0.14.0.data/scripts/uv.exe > .runtime\uv.new || goto fail
move /y .runtime\uv.new .runtime\uv.exe >nul || goto fail
if not exist .venv\Scripts\python.exe (
  .runtime\uv.exe --no-config venv --managed-python --python 3.12 --allow-existing .venv || goto fail
)
echo 2/3  Installing dependencies
.runtime\uv.exe --no-config pip install --python .venv\Scripts\python.exe -r requirements.txt || goto fail
echo 3/3  Checking fonts, FFmpeg and local Mandarin voice
.venv\Scripts\python.exe bootstrap.py %* || goto fail
popd
exit /b 0

:fail
echo Installation failed. Check the message above and INSTALL.md.
popd
exit /b 1
