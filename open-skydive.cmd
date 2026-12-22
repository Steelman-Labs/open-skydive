@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 if exist "%USERPROFILE%\.local\bin\uv.exe" set "PATH=%USERPROFILE%\.local\bin;%PATH%"
uv run open-skydive %*
if errorlevel 1 pause
