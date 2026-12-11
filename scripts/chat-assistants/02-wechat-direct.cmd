@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Client wechat -ConversationMode direct %*
exit /b %ERRORLEVEL%
