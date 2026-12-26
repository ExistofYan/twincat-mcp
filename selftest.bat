@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" selftest
set "rc=%errorlevel%"
pause
exit /b %rc%
