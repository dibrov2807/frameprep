@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -B "%~dp0frameprep_gui.py"
goto done
:python
python -B "%~dp0frameprep_gui.py"
:done
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
