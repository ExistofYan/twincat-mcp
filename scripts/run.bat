@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0.." || exit /b 1
chcp 65001 >nul
if exist "runtime\python.exe" goto bundled
python -I -S -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto normal
py -3 -I -S -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 goto pylauncher
echo Python 3.10+ required. Install it from python.org first.
set "rc=1"
goto done
:bundled
"runtime\python.exe" -I -B -S -X utf8 "server\main.py" %*
goto finish
:pylauncher
py -3 -I -B -S -X utf8 "server\main.py" %*
goto finish
:normal
python -I -B -S -X utf8 "server\main.py" %*
:finish
set "rc=%errorlevel%"
:done
popd
exit /b %rc%
