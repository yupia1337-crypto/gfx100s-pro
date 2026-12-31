@echo off
setlocal
call "%~dp0Build.cmd" --unpack "%~1"
exit /b %errorlevel%
