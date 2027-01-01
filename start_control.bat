@echo off
setlocal DisableDelayedExpansion
call "%~dp0scripts\run.bat" control
set "rc=%errorlevel%"
pause
exit /b %rc%
