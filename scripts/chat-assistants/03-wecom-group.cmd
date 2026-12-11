@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Client wecom -ConversationMode group %*
exit /b %ERRORLEVEL%
