@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" crash
set "rc=%errorlevel%"
pause
exit /b %rc%
