@echo off
setlocal
pushd "%~dp0"
set "TASK=build.py"
if /i "%~1"=="--unpack" (
    set "TASK=tools\unpack.py"
    shift
)
set "PY=.tools\python-3.14.6"
if not exist "inputs\GXUP0004.DAT" (
    echo Put the original GFX100S 2.13 file in inputs\GXUP0004.DAT
    goto fail
)
if exist "%PY%\ready.txt" goto compile
echo Downloading portable Python 3.14.6 ...
if not exist "%PY%" mkdir "%PY%" || goto fail
for /l %%i in (1,1,4) do (
    echo Python download %%i/4
    curl.exe -fL -# --connect-timeout 20 -o ".tools\python.zip" "https://www.python.org/ftp/python/3.14.6/python-3.14.6-embed-amd64.zip" && goto extract
)
goto fail
:extract
tar.exe -xf ".tools\python.zip" -C "%PY%" || goto fail
"%PY%\python.exe" -B -c "import ssl, zipfile, subprocess" || goto fail
echo OK>"%PY%\ready.txt"
:compile
"%PY%\python.exe" -B -X utf8 -u "%TASK%"
if errorlevel 1 goto fail
popd
if /i not "%~1"=="--no-pause" pause
exit /b 0
:fail
echo Stopped. See the message above.
popd
if /i not "%~1"=="--no-pause" pause
exit /b 1
