@echo off
chcp 65001 >nul
call "%~dp0启动接收显示端.bat" %*
exit /b %errorlevel%
