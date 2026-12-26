@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" lan
set "rc=%errorlevel%"
pause
exit /b %rc%
