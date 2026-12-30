@echo off
setlocal
pushd "%~dp0"
set "PY=.tools\python-3.14.6"
if not exist "inputs\GXUP0004.DAT" (
    echo Put the original GFX100S 2.13 file in inputs\GXUP0004.DAT
    goto fail
)
if exist "%PY%\ready.txt" goto compile
echo [1/5] Downloading portable Python 3.14.6 ...
if not exist "%PY%" mkdir "%PY%" || goto fail
curl.exe -fL -# --retry 3 -o ".tools\python.zip" "https://www.python.org/ftp/python/3.14.6/python-3.14.6-embed-amd64.zip" || goto fail
tar.exe -xf ".tools\python.zip" -C "%PY%" || goto fail
"%PY%\python.exe" -B -c "import ssl, zipfile, subprocess" || goto fail
echo OK>"%PY%\ready.txt"
:compile
"%PY%\python.exe" -B -X utf8 -u build.py
if errorlevel 1 goto fail
popd
if /i not "%~1"=="--no-pause" pause
exit /b 0
:fail
echo Build stopped. See the message above.
popd
if /i not "%~1"=="--no-pause" pause
exit /b 1
