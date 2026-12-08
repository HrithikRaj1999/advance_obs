@echo off
rem Advance OBS installer: checks what is needed, then sets up OBS (God Mode / PS5 / PC Game).
rem Close OBS first. Your old OBS files are backed up before anything is changed.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -I install.py %*
) else (
    python -I install.py %* || echo Python 3 is needed: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^), then run this again.
)
echo.
pause
