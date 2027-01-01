@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" start
set "rc=%errorlevel%"
pause
exit /b %rc%
