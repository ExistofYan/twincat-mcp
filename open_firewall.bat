@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" firewall
set "rc=%errorlevel%"
pause
exit /b %rc%
