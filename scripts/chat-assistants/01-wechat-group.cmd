@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Client wechat -ConversationMode group %*
exit /b %ERRORLEVEL%
