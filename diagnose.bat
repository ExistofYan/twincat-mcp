@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" diagnose
set "rc=%errorlevel%"
pause
exit /b %rc%
