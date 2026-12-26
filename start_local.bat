@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" local
set "rc=%errorlevel%"
pause
exit /b %rc%
