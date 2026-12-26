@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" onsite
set "rc=%errorlevel%"
pause
exit /b %rc%
