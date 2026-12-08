@echo off
cd /d "%~dp0"
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw -B "%~dp0scripts\vividia_launcher.py"
) else (
    start "" python -B "%~dp0scripts\vividia_launcher.py"
)
